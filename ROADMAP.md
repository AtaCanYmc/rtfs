# Roadmap

## Product Track Matrix

| Track | Current Baseline | v1.0.0 Target |
| :--- | :--- | :--- |
| **MCP** | FastMCP server (`stdio`/`sse`/`streamable-http`), 13 tools, 6 resources, 5 Jinja2 prompts, `allowed_roots`, progress notifications, Registry publish | Multi-script cross-reference tools, MCP Sampling, OpenTelemetry latency traces |
| **CLI** | 13 Typer commands, uniform `--json` output, shell completion tests (`zsh`/`bash`/`fish`), Rich snapshot suite | Watch mode (`rtfs diff --watch`, `rtfs breakdown --watch`), formatted screenplay PDF export |
| **Skills** | 6-skill suite (`rtfs`, `script-doctor`, `table-read`, `shot-list`, `draft-diff`, `script-corpus`), CI parity & multilingual evals | Domain packs (`tv-bible`, `pitch-deck`, `continuity-check`) with eval fixtures |
| **Package** | `pyrtfs` on PyPI (OIDC + PEP 740), wheel `.j2`/`py.typed` smoke tests, automated Homebrew tap bumps | Official `@rtfs/parser-wasm` npm package for browser/editor extensions |
| **SDK** | Frozen `RTFSClient` v1 contract, `ScriptDocument` v1 schema, streaming `iter_batch_export`, golden-file parser suite | Parquet/Arrow corpus exporter, deterministic subtitle/SRT dialogue alignment |
| **GitHub Repository** | CI matrix (Python 3.11/3.12/3.13), `ruff`, `mypy`, `pytest`, Release Please, benchmark baselines, aligned docs | Automated docs link-checker, `well-document` Markdown gate, signed community provider index |

---

## v0.1.0

- [x] Canonical Pydantic v2 strict AST (`ScriptDocument`, `Scene`, `Action`, `Dialogue`, `Transition`).
- [x] Async HTTP client with per-host rate-limiting, exponential backoff retries, SSRF/redirect guards, and response payload limits.
- [x] Pluggable async `CacheBackend` protocol (`disk://`, `redis://`, `rediss://`, `memory://`, `none://`) configurable via `RTFS_CACHE_URL`, `--cache-url`, `--no-cache`, or SDK injection.
- [x] Provider host allowlists and bounded PDF page extraction (`max_pages=500`).
- [x] Coordinate-clustering PDF screenplay parser via PyMuPDF.
- [x] Indentation and `<b>`-tag HTML screenplay parser via Selectolax Lexbor.
- [x] Plain-text and HTML fallback transcript parser.
- [x] Parallel multi-provider search (`imsdb`, `scriptslug`, `tvwriting`, `subslikescript`) with `rapidfuzz` ranking.
- [x] JSON, Fountain, plain-text, and character/scene analytics exporters.
- [x] Progressive-disclosure FastMCP server (`rtfs mcp`).
- [x] Typer + Rich CLI (`rtfs search`, `rtfs get`, `rtfs stats`, `rtfs mcp`).

## v0.2.0

- [x] Dual-column simultaneous dialogue detection in `PdfScreenplayParser` via horizontal bounding-box overlap (`y0` intersection with separate `x0` columns) and Fountain `^` dual-dialogue export.
- [x] Interactive terminal prompt (`rtfs get --interactive`) to select from ranked search candidates before downloading.
- [x] Scene-level filtering in `rtfs get` and `rtfs parse` (`--character`, `--location`, `--scene-range`).
- [x] Local file parsing support (`rtfs parse ./local_script.pdf --format json`) without provider lookup.
- [x] CLI cache management subcommands (`rtfs cache clear`, `rtfs cache info`).

## v0.3.0

- [x] Final Draft (`.fdx`) XML parser (`FdxParser`) and exporter (`export_fdx`) with `<DualDialogue>` support and XXE/entity-expansion hardening.
- [x] Batch export command (`rtfs batch queries.txt --output-dir ./corpus`) with `--concurrency` semaphore limits.
- [x] DNS resolution pinning in `HttpClient` (`PinnedAsyncNetworkBackend` / `PinnedAsyncHTTPTransport`) to defend against time-of-check to time-of-use (TOCTOU) DNS rebinding.

## v0.4.0: Parser & Format Depth

- [x] Fountain input parser (`FountainParser`) enabling round-trip `.fountain` to `.fdx` and `.json` conversion.
- [x] Scanned/image-only PDF detection with structured diagnostics and an optional OCR hook (`pyrtfs[ocr]`).
- [x] Character alias and parenthetical normalization (`V.O.`, `O.S.`, `CONT'D`) across `stats` and `--character` filters.
- [x] Draft comparison command (`rtfs diff <script_a> <script_b>`) for scene-level and dialogue-level diffs.

## v0.5.0: Corpus, SDK, Skills & MCP Maturity (Current)

- [x] Streaming `JSONL` corpus exporter for large-scale NLP and ML ingestion pipelines.
- [x] Entry-point provider registry (`rtfs.providers`) for third-party screenplay sources.
- [x] Modular FastMCP server (`src/rtfs/mcp/`) with 13 tools, 6 resources, 5 Jinja2-backed prompts, bounded LRU AST cache, and `streamable-http` transport.
- [x] Strict static type-checking (`mypy`) enforced in CI with `py.typed` distribution.
- [x] Optional HTTP/REST API server extra (`pyrtfs[api]`) for self-hosted microservice deployments.
- [x] Production breakdown (`rtfs breakdown`), interactive Textual reader (`rtfs view`), diagnostics (`rtfs doctor`), and Pyodide WASM playground.
- [x] Specialized 6-skill AI agent suite (`skills/rtfs`, `script-doctor`, `table-read`, `shot-list`, `draft-diff`, `script-corpus`).

## v1.0.0: Production Stability

### MCP
- [x] Sync `server.json` version automatically in `release-please-config.json` and publish to the official MCP Registry.
- [x] Add optional `allowed_roots` directory sandboxing for `parse_local_script` in multi-tenant deployments.
- [x] Emit MCP progress notifications during long-running OCR and multi-hundred-page PDF parses.

### CLI
- [x] Add uniform `--json` machine-readable output across `search`, `stats`, `breakdown`, and `doctor`.
- [x] Add automated shell completion smoke tests for `zsh`, `bash`, and `fish`.
- [x] Add CLI snapshot tests covering Rich table formatting and exit codes.

### Skills
- [x] Add evaluation fixtures for `script-doctor`, `table-read`, `shot-list`, `draft-diff`, and `script-corpus`.
- [x] Enforce skill-to-MCP prompt parity checks in CI.
- [x] Expand multilingual screenplay examples (English and Turkish `İÇ.`/`DIŞ.` headings).

### Package
- [x] Enable PyPI Trusted Publishing (OIDC) with PEP 740 build attestations in release workflows.
- [x] Add a wheel-content smoke test verifying `src/rtfs/mcp/templates/*.j2` and `py.typed` are included in built distributions.
- [x] Automate Homebrew tap (`AtaCanYmc/tap/rtfs`) formula bumps on tagged releases.

### SDK
- [x] Freeze `RTFSClient` SDK and `ScriptDocument` v1 API contract with semantic versioning guarantees.
- [x] Versioned `ScriptDocument` JSON Schema (`rtfs schema` / `docs/schema.v1.json`) for downstream validation.
- [x] Add a streaming async iterator interface for `batch_export` on large corpora.
- [x] Build a golden-file regression suite covering PDF, FDX, HTML, and Fountain edge cases.

### GitHub Repository
- [ ] Add a CI docs link-checker and `well-document` Markdown lint gate on pull requests.
- [x] Track `scripts/benchmark.py` latency and memory baselines across releases.
- [x] Keep `CONTRIBUTING.md` and `docs/guides/plugin-kit.md` aligned with new provider and MCP extension points.

---

## v1.1.0: Studio & Agent Intelligence

- [x] **MCP**: Multi-script cross-reference workspace tools (`compare_filmography`, `find_recurring_motifs`), MCP Sampling support for local-model coverage, and OpenTelemetry trace export for tool latency.
- [x] **CLI**: Live watch mode (`rtfs diff --watch`, `rtfs breakdown --watch`) for writers' room editing, plus `rtfs export --pdf` formatted screenplay PDF rendering.
- [x] **Skills**: Domain-specific screenplay packs (`tv-bible`, `pitch-deck`, `continuity-check`) with automated evaluation fixtures.
- [x] **SDK**: Scene-graph embeddings export (`parquet` / `arrow` corpus writer) and deterministic dialogue timeline alignment for subtitle/SRT sync.

## v2.0.0: Distributed Screenplay Platform

- [x] **Ecosystem**: Official WebAssembly (`pyodide`) npm package (`@rtfs/parser-wasm`) for zero-backend browser editors (VS Code Web, Obsidian, Notion).
- [x] **Collaboration**: CRDT/patch-based screenplay revision history (`rtfs patch`) compatible with Final Draft revision colors (Blue, Pink, Yellow, Green).
- [x] **Providers**: Signed community provider index with automated health probes and schema contract validation.
