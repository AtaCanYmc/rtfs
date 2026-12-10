# Roadmap

## Product Track Matrix

| Track | Current Baseline | v2.1+ / v3.0 Target |
| :--- | :--- | :--- |
| **MCP** | 16 tools (`compare_filmography`, `find_recurring_motifs`, `sample_coverage`), 6 resources, 5 Jinja2 prompts, `allowed_roots`, OTel spans, Registry publish | Resource subscriptions (`notifications/resources/updated`), OAuth 2.1 middleware for `streamable-http` |
| **CLI** | 17 Typer commands (`convert --ast-version 2`, `benchmark run/compare`, `export --pdf`, `patch --color`, `diff/breakdown --watch`), uniform `--json`, shell completion & Rich snapshots | `rtfs lint` screenplay formatter/continuity linter with SARIF output |
| **Skills** | 9-skill suite (`rtfs`, `script-doctor`, `table-read`, `shot-list`, `draft-diff`, `script-corpus`, `tv-bible`, `pitch-deck`, `continuity-check`) | Automated multi-turn agent eval harness & storyboard skill pack |
| **Package** | `pyrtfs` on PyPI (OIDC + PEP 740), wheel smoke tests, Homebrew tap bumps, `rtfs-parser-wasm` scaffold | Automated npm publish for `rtfs-parser-wasm` + Playwright browser WASM CI |
| **SDK** | Frozen `RTFSClient` v1 + Native AST v2 SDK (`parse_file_v2`, `export_json_v2`/`load_json_v2`, `export_fountain_v2`, `export_fdx_v2`, `export_txt_v2`, `ExportResult`/`ExportLoss`/`StrictExportError`), 5 native v2 parsers (Fountain, FDX, PDF, HTML, Text) | Element-level PDF bbox/fragment ground truth, GraphML export, Whisper/ASR dailies alignment |
| **GitHub Repository** | CI matrix (3.11–3.13), `ruff`, `mypy`, `pytest` (439 tests), Release Please, corpus v4.0.0 3-mode benchmark gates (`make bench-quality`), signed `providers-index.json` | Automated docs link-checker, `well-document` Markdown gate, Yjs/WebSocket writers' room sync |

## Pre-Launch Checklist (Dec 15 Product Hunt)

- [x] **Distribution Sync (`PyPI` + `homebrew-tap`)**: PyPI latest is `0.1.11`;
  `AtaCanYmc/homebrew-tap` `main` is on `v0.1.11` with a matching SHA256 (`c7654a93…`, verified
  against the GitHub tarball). Local tap clones must `git pull`; no formula bump was needed.
- [x] **Real Pyodide WASM Integration Test**: `packages/parser-wasm/tests/pyodide.mjs`
  (`make wasm-live`) runs real Pyodide and asserts Fountain parse, FDX round-trip, transcript parse,
  and Fountain export. `docs/playground.html` was exercised live end-to-end (`.fountain` and `.txt`
  → distinct `ScriptDocument` ASTs, no console errors).
- [x] **Agent Docs Single Source of Truth**: `.github/copilot-instructions.md` now only points at
  `AGENTS.md`.
- [x] **Zero-Install Launch Surface**: `docs/playground.html` is live and parses client-side;
  `rtfs mcp --read-only` (and `docker compose --profile mcp`) provides a filesystem-free hosted MCP
  surface for demos.
- [x] **Release gate before Pages deploy**: Resolved in `0.1.11`. PyPI and npm both serve `0.1.11`;
  `docs/playground-worker.js` pins `rtfs-parser-wasm@0.1.11`, which jsDelivr returns `200` for, and
  the deployed page parses both Fountain and `.txt`. The npm release also fixed trusted publishing
  by upgrading npm to `^11.5.1` in the workflow (Node 22 bundles npm 10.x, which returns a
  misleading `404` on publish).

## v0.1.0

- [x] Canonical Pydantic v2 strict AST (`ScriptDocument`, `Scene`, `Action`, `Dialogue`,
  `Transition`).
- [x] Async HTTP client with per-host rate-limiting, exponential backoff retries, SSRF/redirect
  guards, and response payload limits.
- [x] Pluggable async `CacheBackend` protocol (`disk://`, `redis://`, `rediss://`, `memory://`,
  `none://`) configurable via `RTFS_CACHE_URL`, `--cache-url`, `--no-cache`, or SDK injection.
- [x] Provider host allowlists and bounded PDF page extraction (`max_pages=500`).
- [x] Coordinate-clustering PDF screenplay parser via PyMuPDF.
- [x] Indentation and `<b>`-tag HTML screenplay parser via Selectolax Lexbor.
- [x] Plain-text and HTML fallback transcript parser.
- [x] Parallel multi-provider search (`imsdb`, `scriptslug`, `tvwriting`, `subslikescript`) with
  `rapidfuzz` ranking.
- [x] JSON, Fountain, plain-text, and character/scene analytics exporters.
- [x] Progressive-disclosure FastMCP server (`rtfs mcp`).
- [x] Typer + Rich CLI (`rtfs search`, `rtfs get`, `rtfs stats`, `rtfs mcp`).

## v0.2.0

- [x] Dual-column simultaneous dialogue detection in `PdfScreenplayParser` via horizontal
  bounding-box overlap (`y0` intersection with separate `x0` columns) and Fountain `^` dual-dialogue
  export.
- [x] Interactive terminal prompt (`rtfs get --interactive`) to select from ranked search candidates
  before downloading.
- [x] Scene-level filtering in `rtfs get` and `rtfs parse` (`--character`, `--location`,
  `--scene-range`).
- [x] Local file parsing support (`rtfs parse ./local_script.pdf --format json`) without provider
  lookup.
- [x] CLI cache management subcommands (`rtfs cache clear`, `rtfs cache info`).

## v0.3.0

- [x] Final Draft (`.fdx`) XML parser (`FdxParser`) and exporter (`export_fdx`) with
  `<DualDialogue>` support and XXE/entity-expansion hardening.
- [x] Batch export command (`rtfs batch queries.txt --output-dir ./corpus`) with `--concurrency`
  semaphore limits.
- [x] DNS resolution pinning in `HttpClient` (`PinnedAsyncNetworkBackend` /
  `PinnedAsyncHTTPTransport`) to defend against time-of-check to time-of-use (TOCTOU) DNS rebinding.

## v0.4.0: Parser & Format Depth

- [x] Fountain input parser (`FountainParser`) enabling round-trip `.fountain` to `.fdx` and `.json`
  conversion.
- [x] Scanned/image-only PDF detection with structured diagnostics and an optional OCR hook
  (`pyrtfs[ocr]`).
- [x] Character alias and parenthetical normalization (`V.O.`, `O.S.`, `CONT'D`) across `stats` and
  `--character` filters.
- [x] Draft comparison command (`rtfs diff <script_a> <script_b>`) for scene-level and
  dialogue-level diffs.

## v0.5.0: Corpus, SDK, Skills & MCP Maturity (Current)

- [x] Streaming `JSONL` corpus exporter for large-scale NLP and ML ingestion pipelines.
- [x] Entry-point provider registry (`rtfs.providers`) for third-party screenplay sources.
- [x] Modular FastMCP server (`src/rtfs/mcp/`) with 13 tools, 6 resources, 5 Jinja2-backed prompts,
  bounded LRU AST cache, and `streamable-http` transport.
- [x] Strict static type-checking (`mypy`) enforced in CI with `py.typed` distribution.
- [x] Optional HTTP/REST API server extra (`pyrtfs[api]`) for self-hosted microservice deployments.
- [x] Production breakdown (`rtfs breakdown`), interactive Textual reader (`rtfs view`), diagnostics
  (`rtfs doctor`), and Pyodide WASM playground.
- [x] Specialized 6-skill AI agent suite (`skills/rtfs`, `script-doctor`, `table-read`, `shot-list`,
  `draft-diff`, `script-corpus`).

## v1.0.0: Production Stability

### MCP

- [x] Sync `server.json` version automatically in `release-please-config.json` and publish to the
  official MCP Registry.
- [x] Add optional `allowed_roots` directory sandboxing for `parse_local_script` in multi-tenant
  deployments.
- [x] Emit MCP progress notifications during long-running OCR and multi-hundred-page PDF parses.

### CLI

- [x] Add uniform `--json` machine-readable output across `search`, `stats`, `breakdown`, and
  `doctor`.
- [x] Add automated shell completion smoke tests for `zsh`, `bash`, and `fish`.
- [x] Add CLI snapshot tests covering Rich table formatting and exit codes.

### Skills

- [x] Add evaluation fixtures for `script-doctor`, `table-read`, `shot-list`, `draft-diff`, and
  `script-corpus`.
- [x] Enforce skill-to-MCP prompt parity checks in CI.
- [x] Expand multilingual screenplay examples (English and Turkish `İÇ.`/`DIŞ.` headings).

### Package

- [x] Enable PyPI Trusted Publishing (OIDC) with PEP 740 build attestations in release workflows.
- [x] Add a wheel-content smoke test verifying `src/rtfs/mcp/templates/*.j2` and `py.typed` are
  included in built distributions.
- [x] Automate Homebrew tap (`AtaCanYmc/tap/rtfs`) formula bumps on tagged releases.

### SDK

- [x] Freeze `RTFSClient` SDK and `ScriptDocument` v1 API contract with semantic versioning
  guarantees.
- [x] Versioned `ScriptDocument` JSON Schema (`rtfs schema` / `docs/schema.v1.json`) for downstream
  validation.
- [x] Add a streaming async iterator interface for `batch_export` on large corpora.
- [x] Build a golden-file regression suite covering PDF, FDX, HTML, and Fountain edge cases.

### GitHub Repository

- [ ] Add a CI docs link-checker and `well-document` Markdown lint gate on pull requests.
- [x] Track `scripts/benchmark.py` latency and memory baselines across releases.
- [x] Keep `CONTRIBUTING.md` and `docs/guides/plugin-kit.md` aligned with new provider and MCP
  extension points.

## v1.1.0: Studio & Agent Intelligence

- [x] **MCP**: Multi-script cross-reference workspace tools (`compare_filmography`,
  `find_recurring_motifs`), MCP Sampling support for local-model coverage, and OpenTelemetry trace
  export for tool latency.
- [x] **CLI**: Live watch mode (`rtfs diff --watch`, `rtfs breakdown --watch`) for writers' room
  editing, plus `rtfs export --pdf` formatted screenplay PDF rendering.
- [x] **Skills**: Domain-specific screenplay packs (`tv-bible`, `pitch-deck`, `continuity-check`)
  with automated evaluation fixtures.
- [x] **SDK**: Scene-graph embeddings export (`parquet` / `arrow` corpus writer) and deterministic
  dialogue timeline alignment for subtitle/SRT sync.

## v2.0.0: Distributed Screenplay Platform

- [x] **Ecosystem**: Official WebAssembly (`pyodide`) npm package (`rtfs-parser-wasm`) for
  zero-backend browser editors (VS Code Web, Obsidian, Notion).
- [x] **Collaboration**: CRDT/patch-based screenplay revision history (`rtfs patch`) compatible with
  Final Draft revision colors (Blue, Pink, Yellow, Green).
- [x] **Providers**: Signed community provider index with automated health probes and schema
  contract validation.

## v2.1.0: Native AST v2 & Semantic Round-Trip (Completed)

- [x] **Native AST v2 Parsers (All 5 Formats)**: Direct `ScriptDocumentV2` emission
  (`native_v2=True`) for Fountain (`FountainParserV2`), FDX (`FdxParserV2`), PDF
  (`PdfScreenplayParserV2` + `PdfWorkerManager.parse_v2()`), HTML (`HtmlScreenplayParserV2`), and
  Transcript (`TranscriptParserV2`) with document-wide unique IDs and recursive `validate_ast_v2()`.
- [x] **Native AST v2 Exporters & Public SDK**: `parse_file_v2`, `export_json_v2`/`load_json_v2`,
  `export_fountain_v2`, `export_fdx_v2`, and `export_txt_v2` with typed `ExportResult`,
  `ExportLoss`, and `StrictExportError` — zero `v2_to_v1()` projection.
- [x] **CLI & Benchmark Gates**:
  `rtfs convert --ast-version 2 --format json|fountain|fdx|txt [--strict] [--losses-json]`, corpus
  `v4.0.0` (29 fixtures), 3-mode CI regression gates (`make bench-quality`),
  `mean_source_page_accuracy`, and `evaluate_native_roundtrip_v2()`.

## Milestone 18: Native AST v2 Semantic Identity

- [x] **18A:**
  [Versioned semantic normalization, content fingerprints, and feature extraction](docs/semantic-identity.md).
- [x] **18B:**
  [Scene similarity, bounded candidate generation, and duplicate-aware correspondence](docs/semantic-identity.md#scene-matching-in-milestone-18b).
- [x] **18C:**
  [Element correspondence and conservative split/merge evidence](docs/semantic-identity.md#element-correspondence-in-milestone-18c).
- [x] **18D:**
  [Persistent identity and revision lineage](docs/semantic-identity.md#persistent-identity-and-revision-lineage-in-milestone-18d).
- [x] **18E:**
  [Independent identity evaluation](docs/identity-benchmark.md), [public SDK](docs/guides/identity-sdk.md), and [identity CLI](docs/guides/cli-and-mcp.md#semantic-identity-cli).

## Milestone 19: Semantic Revision

- [x] **19A:**
  [Native AST v2 semantic diff](docs/semantic-revision.md) with correspondence and validated lineage modes.
- [x] **19B:** Versioned [semantic patch contract and compiler](docs/semantic-revision.md#semantic-patch-compilation-milestone-19b).
- [ ] **19C:** Validate and apply semantic patches transactionally.

## v2.1.0: Production & Ecosystem Automation

- [ ] **MCP**: Streaming scene-level resource subscriptions (`notifications/resources/updated`) and
  multi-tenant OAuth 2.1 / bearer-token middleware for `streamable-http`.
- [ ] **CLI**: `rtfs lint` screenplay formatting and continuity linter (configurable ruleset for
  scene headings, orphaned dual dialogue, and pacing thresholds) with SARIF output for GitHub Code
  Scanning.
- [x] **Package**: Automated npm publishing for `rtfs-parser-wasm` with TypeScript build and
  Playwright browser WASM smoke tests in CI.
- [ ] **SDK**: Fountain and FDX round-trip comment/note preservation (`[[note]]`, `<ScriptNote>`)
  and character-graph export to GraphML / Cytoscape JSON.

## v3.0.0: Multimodal Screenplay Studio

- [ ] **Audio & Video Alignment**: Whisper/ASR transcript ingestion aligning raw dailies audio
  directly to `ScriptDocument` scenes and generating timecoded script supervisor logs.
- [ ] **Storyboard & Pre-Vis**: Scene-to-shotlist structured JSON schema (`rtfs.storyboard.v1`) for
  downstream video/image generation pipelines and animatic tools.
- [ ] **Real-Time Writers' Room**: WebSocket/Yjs CRDT sync bridge between `rtfs-parser-wasm` browser
  editors and `rtfs serve` / `rtfs patch`.
