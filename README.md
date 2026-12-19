<div align="center">
  <img src="assets/logo.svg" alt="rtfs logo" width="140" height="140" />
  <h1>rtfs</h1>
  <p><strong>An open-source engine for screenplay parsing, export, and revision analysis</strong></p>

[![CI](https://github.com/AtaCanYmc/rtfs/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/rtfs/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/AtaCanYmc/rtfs/graph/badge.svg)](https://codecov.io/gh/AtaCanYmc/rtfs)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/AtaCanYmc/rtfs/badge)](https://scorecard.dev/viewer/?uri=github.com/AtaCanYmc/rtfs)
[![Pages](https://github.com/AtaCanYmc/rtfs/actions/workflows/pages.yml/badge.svg)](https://atacanymc.github.io/rtfs/)
[![PyPI](https://img.shields.io/pypi/v/pyrtfs.svg)](https://pypi.org/project/pyrtfs/)
[![npm](https://img.shields.io/npm/v/rtfs-parser-wasm?label=npm%20wasm)](https://www.npmjs.com/package/rtfs-parser-wasm)
[![Homebrew](https://img.shields.io/badge/Homebrew-AtaCanYmc%2Ftap%2Frtfs-FBB040?logo=homebrew&logoColor=white)](https://github.com/AtaCanYmc/homebrew-tap/blob/main/Formula/rtfs.rb)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

[![rtfs - Parse movie & TV screenplays into a typed AST + MCP server | Product Hunt](https://api.producthunt.com/widgets/embed-image/v1/featured.svg?post_id=1346351&theme=light&t=1796580156445)](https://www.producthunt.com/products/rtfs?embed=true&utm_source=badge-featured&utm_medium=badge&utm_campaign=badge-rtfs)
</div>

`rtfs` turns PDF, Final Draft, Fountain, HTML, and text transcripts into typed scene, action, and dialogue data. Use it to build a screenplay corpus, convert a script, or inspect changes between drafts. The engine is available through a CLI, Python SDK, FastMCP server, and optional HTTP API.

[Read the docs](https://atacanymc.github.io/rtfs/docs.html) · [Try the browser playground](https://atacanymc.github.io/rtfs/playground.html) · [Install locally](#quick-start) · [Read the revision guide](docs/semantic-revision.md)

| Workflow | Start here |
| :--- | :--- |
| Parse or convert a local script | Inspect the AST in the [browser playground](https://atacanymc.github.io/rtfs/playground.html), then use the [CLI](docs/guides/cli-and-mcp.md) for local files and batches. |
| Review a rewrite | Run the [Fountain revision example](docs/semantic-revision.md#fountain-example) to see scene reordering, dialogue edits, and unresolved split evidence. |
| Build an agent or data pipeline | Start with [FastMCP tools and resources](docs/guides/cli-and-mcp.md) or [stream scene records as JSONL](docs/guides/recipes.md#1-stream-jsonl-corpora-for-ml--nlp-pipelines). |

The browser playground parses supported text formats on your device. PDF parsing in the playground uses a separately configured `rtfs serve` backend.

## Launch Video

[![rtfs launch video: I got tired of regexing movie scripts, so I built "rtfs"](https://img.youtube.com/vi/6BLcMkF6yAY/maxresdefault.jpg)](https://youtu.be/6BLcMkF6yAY)

60 seconds on the coordinate math behind the parser: `header_cutoff = 50.0`, `cluster_tolerance = 8.0`, and dual dialogue.

## Terminal Demo

![rtfs terminal demo](assets/demo.gif)

Recorded with [VHS](https://github.com/charmbracelet/vhs) from [`assets/demo.tape`](assets/demo.tape): `rtfs search`, `rtfs stats`, and typed JSON AST export via `rtfs get --format json`.

## Table of Contents

- [Launch Video](#launch-video)
- [Terminal Demo](#terminal-demo)
- [Quick Start](#quick-start)
- [Architecture](#architecture)
- [MCP Server](#mcp-server)
- [HTTP API](#http-api)
- [Caching](#caching)
- [Repository Layout](#repository-layout)
- [CLI Reference](#cli-reference)
- [Python SDK](#python-sdk)
- [Module Documentation & Examples](#module-documentation--examples)
- [FAQ](#faq)
- [Development & Verification](#development--verification)
- [License](#license)

## Quick Start

### Quick Start (Docker)

Run the HTTP API with a Redis cache from this repository:

```bash
docker compose up -d
curl -s http://127.0.0.1:8000/health
curl -s http://127.0.0.1:8000/metrics | head
```

The container installs the `api`, `redis`, and `ocr` extras and serves `/search`, `/parse`, `/stats`, and `/metrics` on port 8000. See [HTTP API Server](docs/guides/api.md) for requests, API keys, and rate limits. To run the published image without building:

```bash
docker run -d --name rtfs-api -p 8000:8000 -e RTFS_CACHE_URL=memory:// ghcr.io/atacanymc/rtfs:latest
```

### Quick Start (Local CLI)

Install via Homebrew or `pip` / `uv`:

```bash
# Homebrew (macOS & Linux)
brew install AtaCanYmc/tap/rtfs

# PyPI
pip install "pyrtfs[all]"

# Local editable install
uv pip install -e ".[dev]"
rtfs --help
```

Search across configured screenplay providers:

```bash
rtfs search "The Matrix"
```

Fetch, parse, filter, or interactively choose a screenplay to export to Fountain, JSON, streaming JSONL, plain text, or Final Draft (`.fdx`):

```bash
rtfs get "The Matrix" --format fountain --output matrix.fountain
rtfs get "The Matrix" --format fdx --output matrix.fdx
rtfs get "The Matrix" --format jsonl --output matrix.jsonl
rtfs get "The Matrix" --interactive --character "MORPHEUS" --scene-range "1-20"
```

Parse a local screenplay file (`.pdf`, `.fdx`, `.html`, `.txt`) offline without querying providers:

```bash
rtfs parse ./local_script.pdf --format json --output parsed.json
```

Batch export a list of titles or URLs with bounded concurrency:

```bash
rtfs batch queries.txt --output-dir ./corpus --format fountain --concurrency 3
```

Inspect or clear the local/remote script cache:

```bash
rtfs cache info
rtfs cache clear
```

Compute scene and character dialogue metrics:

```bash
rtfs stats "The Matrix"
```

Check the runtime, optional extras, and cache configuration:

```bash
rtfs doctor
```

## Architecture

`rtfs` separates upstream HTTP retrieval from structural parsing. Every provider returns a `RawScript` payload containing raw bytes or strings alongside `ScriptMetadata`. Specialized parsers transform `RawScript` into a canonical `ScriptDocument` AST before handing it to exporters or the progressive-disclosure MCP layer.

![rtfs architecture pipeline](assets/diagrams/rtfs-pipeline.svg)

### Parsing Mechanics

1. **PDF Coordinate Clustering & Dual-Column Dialogue (`PdfScreenplayParser`)**: Extracts text spans and bounding boxes via PyMuPDF `page.get_text("dict")`. Strips headers above `y0 < 50`, footers below `y1 > 740`, page numbers, revision stamps, and continuation markers. Groups horizontal `x0` offsets within an 8pt tolerance to classify action margins, dialogue columns, parentheticals, character cues, and right-aligned transitions. Detects side-by-side simultaneous dual dialogue via vertical `y0`/`y1` overlap across separated `x0` columns (`Dialogue.dual = True`, exported with `^` in Fountain and `<DualDialogue>` in Final Draft `.fdx`).
2. **Final Draft XML (`FdxParser` & `export_fdx`)**: Parses and exports Final Draft `.fdx` XML files (`<FinalDraft DocumentType="Script" Version="5">`) using a DTD/entity-disabled `expat` stream parser and XML 1.0 control-character sanitizer.
3. **HTML Indentation & Tag Parsing (`HtmlScreenplayParser`)**: Extracts `<td class="scrtext"><pre>` blocks from IMSDb documents. Handles both `<b>`-delimited character cues and whitespace-indented scripts through 1D margin clustering.
4. **Fountain (`FountainParser`)**: Parses title-page metadata, forced scene headings, transitions, character cues, parentheticals, and `^` dual dialogue into the same AST.
5. **Transcript Normalization (`TranscriptParser`)**: Parses `SPEAKER: line` patterns and bracketed stage directions from HTML or plain-text transcripts into `ScriptDocument` scenes.
6. **Scanned PDFs (`ScannedPdfError`)**: Detects image-only pages and raises `ScannedPdfError` unless `ocr_hook` or `--ocr` supplies extracted text. See [OCR & Scanned PDFs](docs/guides/ocr.md).

## MCP Server

Full feature-length screenplays typically span 25,000 to 35,000 tokens. The `rtfs` Model Context Protocol (MCP) server exposes progressive-disclosure tools so AI agents can search titles, inspect the scene heading index, fetch bounded scene ranges (max 10 scenes per call), or filter dialogue by character and keyword without exhausting their context window.

### Installation

```bash
pip install "pyrtfs[mcp]"
# or install all optional extras (Redis + MCP)
pip install "pyrtfs[all]"
```

### Exposed MCP Tools & Resources

| Tool / Resource | Parameters | Description |
| :--- | :--- | :--- |
| `search_scripts` | `query`, `allow_transcript=False`, `limit=10` | Searches across active providers and returns concise metadata records. |
| `get_script_overview` | `query_or_url`, `source=None` | Returns metadata, total scene count, top 15 speaking characters, and a full `scene_index` (`scene_number`, `heading`) without dumping body text. |
| `get_scenes` | `query_or_url`, `start_scene`, `end_scene=None`, `format="fountain"` | Returns a single scene or inclusive range (hard-capped at 10 scenes per call) in Fountain or JSON format. |
| `search_dialogue` | `query_or_url`, `character=None`, `keyword=None`, `limit=30` | Case-insensitive filtering of dialogue turns by character name and/or keyword. |
| `get_script_stats` | `query_or_url` | Returns scene counts, `INT.` vs. `EXT.` breakdown, dialogue-to-action ratio, and character distribution. |
| `search_scenes_semantic` | `query_or_url`, `query`, `top_k=5` | Ranks scenes by semantic similarity. Requires `pyrtfs[semantic]`; capped at 10 scenes per call. |
| `diff_scripts` | `query_or_url_a`, `query_or_url_b` | Scene and normalized dialogue diff between two scripts. |
| `search_action` | `query_or_url`, `keyword`, `limit=30` | Search action/description lines by keyword. |
| `get_character_profile` | `query_or_url`, `character`, `sample_limit=5` | Returns turns, word count, scene numbers, modifiers, and co-occurring cast. |
| `get_production_breakdown` | `query_or_url`, `source=None` | Locations, `INT`/`EXT`, character continuity, and `~1pg/min` runtime estimate. |
| `parse_local_script` | `path`, `ocr=False` | Parse local `.pdf`/`.fdx`/`.fountain`/`.html`/`.txt` offline with `allowed_roots` sandboxing and progress notifications. Omitted with `--read-only`. |
| `compare_filmography` | `queries_or_paths`, `source=None` | Cross-script pacing, `INT`/`EXT`, and dialogue-to-action comparison. Omitted with `--read-only`. |
| `find_recurring_motifs` | `queries_or_paths`, `min_scripts=2`, `top_n=20` | Detect recurring lexical motifs across multiple scripts. Omitted with `--read-only`. |
| `sample_coverage` | `query_or_url`, `max_tokens=800` | Generate screenplay coverage via MCP Sampling when supported by the client. |
| `list_providers` / `get_cache_info` | — | List active providers and inspect cache backend diagnostics. |
| `rtfs://script/{source}/{slug}/fountain` | `source`, `slug` | MCP resource returning the complete Fountain screenplay when a client explicitly attaches it. |
| `rtfs://script/{source}/{slug}/overview` | `source`, `slug` | Script metadata, top characters, and scene index resource. |
| `rtfs://script/{source}/{slug}/scenes/{offset}/{limit}` | `source`, `slug`, zero-indexed `offset`, `limit` | Paginated scene chunk resource for bounded-context workflows. |
| `rtfs://script/{source}/{slug}/stats` | `source`, `slug` | Scene, character, interaction, and pacing analytics as JSON. |
| `rtfs://script/{source}/{slug}/breakdown` | `source`, `slug` | Production breakdown resource as JSON. |
| `rtfs://schema/script-document` | — | Canonical `ScriptDocument` JSON Schema. |

Built-in Jinja2 prompts (`script_coverage`, `table_read`, `shot_list`, `draft_comparison`, `character_study`), `allowed_roots` / `RTFS_MCP_ALLOWED_ROOTS` directory sandboxing, optional OpenTelemetry spans, and `stdio` / `sse` / `streamable-http` transports are included. See [skills/README.md](skills/README.md) for the 9-skill AI agent suite.

### Hosted Read-Only Endpoint (demo surface)

`--read-only` omits every tool that can touch the local filesystem (`parse_local_script`, `diff_scripts`, `compare_filmography`, `find_recurring_motifs`), leaving search, overview, scenes, dialogue, stats, and resources. That is the safe surface for a public demo:

```bash
rtfs mcp --transport streamable-http --read-only --host 0.0.0.0 --port 8001
```

`docker compose --profile mcp up -d` runs the same service from `docker-compose.yml`. Add `--read-only` there before exposing port `8001` publicly. The `mcp` extra is pinned to `mcp>=1.21.1,<2`; MCP 2.x renamed `mcp.server.fastmcp` to `mcp.server.mcpserver` and is not supported yet.

### Client Configuration (`claude_desktop_config.json` / Cursor)

```json
{
  "mcpServers": {
    "rtfs": {
      "command": "uvx",
      "args": ["--from", "pyrtfs[mcp]", "rtfs", "mcp"],
      "env": {
        "RTFS_CACHE_URL": "disk://~/.cache/rtfs"
      }
    }
  }
}
```

Or if installed directly into an environment:

```json
{
  "mcpServers": {
    "rtfs": {
      "command": "rtfs",
      "args": ["mcp", "--transport", "stdio"]
    }
  }
}
```

## HTTP API

Install the optional extra and start the server:

```bash
pip install "pyrtfs[api]"
rtfs serve --host 127.0.0.1 --port 8000 --cache-url "disk://~/.cache/rtfs"
```

```bash
curl -s "http://127.0.0.1:8000/health"
curl -s "http://127.0.0.1:8000/search?q=The%20Matrix"
curl -s -X POST "http://127.0.0.1:8000/parse" \
  -H "Content-Type: application/json" \
  -d '{"query_or_url": "The Matrix", "source": "all"}'
```

| Variable | Description |
| :--- | :--- |
| `RTFS_CACHE_URL` | Cache backend URI used by every request. |
| `RTFS_API_KEYS` | Comma-separated keys accepted through `X-API-Key` or `Authorization: Bearer`. Unset disables auth for `/search`, `/parse`, and `/stats`. |
| `RTFS_RATE_LIMIT` | Requests per minute per API key, or per client IP when authentication is disabled. Default `60`, `0` disables the limiter. |

`/health` stays public. Set `RTFS_METRICS_PUBLIC=false` to apply the configured authentication and rate limit to `/metrics`. Request and response details live in [HTTP API Server](docs/guides/api.md).

## Caching

`rtfs` uses a pluggable async `CacheBackend` protocol operating strictly on `bytes`. By default, responses cache locally on disk at `~/.cache/rtfs` using `DiskCacheBackend`.

### Supported Cache URIs

| URI Pattern | Backend Class | Description |
| :--- | :--- | :--- |
| `disk://~/.cache/rtfs` | `DiskCacheBackend` | Default SQLite-backed disk cache offloaded via `asyncio.to_thread`. |
| `redis://localhost:6379/0` | `RedisCacheBackend` | Async Redis cache (`rediss://` also supported). Requires `pip install pyrtfs[redis]`. |
| `memory://` | `MemoryCacheBackend` | Ephemeral in-memory dictionary with monotonic TTL expiration. |
| `none://` | `NullCacheBackend` | No-op cache backend (equivalent to `--no-cache`). |

### Configuring Cache via Environment or CLI

```bash
# Override via environment variable
export RTFS_CACHE_URL="redis://localhost:6379/0"
rtfs search "The Matrix"

# Override per command via --cache-url
rtfs get "The Matrix" --cache-url "disk:///tmp/rtfs-cache"

# Disable caching for a single invocation
rtfs stats "The Matrix" --no-cache
```

To use the Redis backend, install the optional `redis` extra:

```bash
pip install "pyrtfs[redis]"
```

## Repository Layout

```text
rtfs/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE/
│   └── workflows/            # ci, docker, pages, release-please, homebrew-tap
├── assets/
│   ├── diagrams/             # pipeline and architecture diagrams (SVG + HTML)
│   ├── demo.gif              # terminal demo recording
│   ├── demo.tape             # reproducible VHS tape for demo.gif
│   ├── logo.svg
│   └── social-preview.png    # Open Graph & Twitter Card image (1280x640)
├── bruno/                    # HTTP API collection with response assertions
├── docs/                     # reference guides, Pages site, WASM playground
├── scripts/
│   └── benchmark.py
├── skills/
│   └── rtfs/
│       ├── README.md
│       └── SKILL.md
├── src/rtfs/
│   ├── api/
│   │   └── server.py         # optional FastAPI service
│   ├── cli/
│   │   ├── formatting.py
│   │   ├── main.py           # Typer entry point
│   │   └── tui.py            # optional Textual viewer
│   ├── core/
│   │   ├── cache/            # disk, redis, memory, and null backends
│   │   ├── aggregator.py
│   │   ├── client.py
│   │   ├── diff.py
│   │   ├── http.py
│   │   ├── models.py
│   │   ├── network.py
│   │   └── semantic.py
│   ├── exporters/            # json, jsonl, fountain, fdx, txt, stats, breakdown
│   ├── mcp/
│   │   └── server.py
│   ├── parsers/
│   │   ├── pdf/              # extraction, dual-column detection, OCR hook
│   │   ├── base.py
│   │   ├── fdx.py
│   │   ├── fountain.py
│   │   ├── html_screenplay.py
│   │   ├── pdf_screenplay.py
│   │   └── transcript.py
│   └── providers/            # imsdb, scriptslug, tvwriting, subslikescript
├── tests/
│   ├── e2e/
│   ├── fixtures/
│   └── test_*.py
├── CHANGELOG.md
├── CONTRIBUTING.md
├── Dockerfile
├── docker-compose.yml
├── LICENSE
├── Makefile
├── pyproject.toml
├── README.md
├── release-please-config.json
├── ROADMAP.md
├── SECURITY.md
├── server.json
└── ...
```

## CLI Reference

| Command | Argument / Flag | Default | Description |
| :--- | :--- | :--- | :--- |
| `rtfs search` | `<query>` | Required | Title query string to match across providers. |
| `rtfs search` | `--source`, `-s` | `all` | Filter by provider: `all`, `imsdb`, `scriptslug`, `tvwriting`, `subslikescript`. |
| `rtfs search` | `--allow-transcript` | `False` | Include fallback subtitle transcripts from `subslikescript`. |
| `rtfs search` | `--cache-url` | `None` | Cache backend URI (`disk://`, `redis://`, `memory://`, `none://`). Overrides `RTFS_CACHE_URL`. |
| `rtfs search` | `--no-cache` | `False` | Disable caching (`none://`). Takes precedence over `--cache-url`. |
| `rtfs search` | `--json` | `False` | Emit machine-readable JSON output (also supported on `stats`, `breakdown`, `doctor`). |
| `rtfs export` | `<script_path> --pdf <out>` | Required | Render a local screenplay into a formatted US Letter PDF. |
| `rtfs convert` | `<script_path> --format <fmt>` | `fountain` | Convert local screenplay (`json\|fountain\|fdx\|txt`) with `--ast-version 1\|2`, `--strict`, `--losses-json`, `-o`. |
| `rtfs benchmark run` | `--ast-version 1\|2` | `1` | Run offline benchmark corpus (`--require-native`, `--output`, `--markdown`). |
| `rtfs benchmark compare` | `<base> <curr> --max-drop` | `0.02` | Compare benchmark reports with strict corpus/AST/fixture compatibility checks. |
| `rtfs identity` | `fingerprint\|match\|init\|advance\|validate\|benchmark` | JSON | Compare native AST v2 content and persist revision identities. See the [identity CLI reference](docs/guides/cli-and-mcp.md#semantic-identity-cli). |
| `rtfs revise` | `diff\|compile\|apply` | JSON | Diff revisions, compile semantic patches, and apply them to their exact source. See the [revision CLI reference](docs/guides/cli-and-mcp.md#semantic-revision-cli). |
| `rtfs patch` | `<a_path> <b_path> --color` | `Blue` | Generate a Final Draft revision-color (`Blue\|Pink\|Yellow\|Green`) `ScreenplayPatch` JSON. |
| `rtfs get` | `<query_or_url>` | Required | Title query string or direct script URL. |
| `rtfs get` | `--format`, `-f` | `fountain` | Output format: `json`, `jsonl`, `fountain`, `txt`, `fdx`. |
| `rtfs get` | `--output`, `-o` | `None` | Destination file path. Writes to `stdout` when omitted. |
| `rtfs get` | `--interactive`, `-i` | `False` | Prompt to select from ranked search candidates before downloading. |
| `rtfs get` | `--character` | `None` | Filter scenes containing dialogue by character (case-insensitive substring). |
| `rtfs get` | `--location` | `None` | Filter scenes matching location or heading substring. |
| `rtfs get` | `--scene-range` | `None` | Filter 1-indexed inclusive scene range (e.g. `1-10` or `5`). |
| `rtfs get` | `--mermaid` | `False` | Emit character interaction and pacing Mermaid diagrams. |
| `rtfs get` | `--source`, `-s` | `all` | Restrict search to a single provider. |
| `rtfs get` | `--allow-transcript` | `False` | Fall back to transcript sources when screenplay sources miss. |
| `rtfs get` | `--cache-url` | `None` | Cache backend URI. Overrides `RTFS_CACHE_URL`. |
| `rtfs get` | `--no-cache` | `False` | Disable caching (`none://`). |
| `rtfs parse` | `<file_path>` | Required | Local screenplay or transcript path (`.pdf`, `.fdx`, `.html`, `.txt`, `.fountain`). |
| `rtfs parse` | `--format`, `-f` | `fountain` | Output format: `json`, `jsonl`, `fountain`, `txt`, `fdx`. |
| `rtfs parse` | `--output`, `-o` | `None` | Destination file path. Writes to `stdout` when omitted. |
| `rtfs parse` | `--title` | `None` | Override the inferred script title. |
| `rtfs parse` | `--content-type`, `--type` | `None` | Explicit parser type: `pdf`, `fdx`, `html`, `text`, `fountain`. |
| `rtfs parse` | `--ocr` | `False` | Run Tesseract OCR on scanned PDFs. Requires `pyrtfs[ocr]`. |
| `rtfs parse` | `--character` | `None` | Filter scenes containing dialogue by character. |
| `rtfs parse` | `--location` | `None` | Filter scenes matching location or heading substring. |
| `rtfs parse` | `--scene-range` | `None` | Filter 1-indexed inclusive scene range. |
| `rtfs batch` | `<queries_file>` | Required | Text file with one title query or URL per line (`#` comments ignored). |
| `rtfs batch` | `--output-dir`, `-o` | Required | Directory to write exported script files. |
| `rtfs batch` | `--format`, `-f` | `fountain` | Output format: `json`, `jsonl`, `fountain`, `txt`, `fdx`. |
| `rtfs batch` | `--concurrency`, `-c` | `3` | Maximum concurrent downloads and parses (`>= 1`). |
| `rtfs cache info` | `--cache-url` | `None` | Inspect backend, location, entry count, and byte size. |
| `rtfs cache info` | `--format`, `-f` | `table` | Output format: `table` or `json`. |
| `rtfs cache clear` | `--cache-url` | `None` | Clear all entries in the configured cache backend. |
| `rtfs stats` | `<query_or_url>` | Required | Title query string or direct script URL to analyze. |
| `rtfs stats` | `--source`, `-s` | `all` | Restrict search to a single provider. |
| `rtfs stats` | `--allow-transcript` | `False` | Allow transcript sources for statistics calculation. |
| `rtfs stats` | `--mermaid` | `False` | Emit character interaction and pacing Mermaid diagrams. |
| `rtfs stats` | `--cache-url` | `None` | Cache backend URI. Overrides `RTFS_CACHE_URL`. |
| `rtfs stats` | `--no-cache` | `False` | Disable caching (`none://`). |
| `rtfs diff` | `<script_a>` `<script_b>` | Required | Compare two local scripts at the scene and normalized dialogue level. |
| `rtfs breakdown` | `<script_path>` | Required | Print a JSON production breakdown with locations, characters, per-scene INT/EXT, and estimated minutes. |
| `rtfs view` | `<script_path>` | Required | Open the interactive Textual viewer. Requires `pyrtfs[tui]`. |
| `rtfs view` | `--diff` | `None` | Second script to compare side by side. |
| `rtfs view` | `--character` | `None` | Highlight dialogue for one character. |
| `rtfs schema` | - | - | Print the `ScriptDocument` JSON Schema. |
| `rtfs doctor` | - | - | Check Python, cache configuration, optional extras, and external binaries. |
| `rtfs serve` | `--host` | `127.0.0.1` | Bind host for the HTTP API. Requires `pyrtfs[api]`. |
| `rtfs serve` | `--port` | `8000` | Bind port for the HTTP API. |
| `rtfs serve` | `--cache-url` | `None` | Cache backend URI. Overrides `RTFS_CACHE_URL`. |
| `rtfs mcp` | `--transport`, `-t` | `stdio` | MCP transport protocol: `stdio`, `sse`, or `streamable-http`. |
| `rtfs mcp` | `--host` | `127.0.0.1` | Bind host for network transports. |
| `rtfs mcp` | `--port` | `8000` | Bind port for network transports. |
| `rtfs mcp` | `--cache-url` | `None` | Cache backend URI. Overrides `RTFS_CACHE_URL`. |
| `rtfs mcp` | `--no-cache` | `False` | Disable caching (`none://`). |
| `rtfs mcp` | `--allowed-root` | `None` | Restrict local parsing to a directory (repeatable). |
| `rtfs mcp` | `--read-only` | `False` | Omit tools that can touch the local filesystem (hosted demo). |

## Python SDK

### Native AST v2 SDK (Recommended for Rich Semantics & Source Mapping)

```python
import rtfs

# Parse any supported local format (.fountain, .fdx, .pdf, .html, .txt) directly to AST v2
parsed = rtfs.parse_file_v2("script.fountain")
assert parsed.native_v2 is True

# Lossless JSON round-trip
json_exp = rtfs.export_json_v2(parsed.document)
restored = rtfs.load_json_v2(json_exp.content)
assert restored == parsed.document

# Native Fountain / FDX / TXT export with typed ExportLoss reporting (or strict=True)
fdx_exp = rtfs.export_fdx_v2(parsed.document, strict=False)
for loss in fdx_exp.losses:
    print(loss.code, loss.message)
```

### Semantic identity SDK

Import `rtfs.identity` to fingerprint native AST v2 documents, inspect scene and element correspondence, and advance versioned identity snapshots. The CLI exposes the same offline workflows.

```bash
rtfs identity init draft-a.fountain --lineage screenplay --revision a -o a.json
rtfs identity advance a.json draft-a.fountain draft-b.fdx --revision b -o b.json
rtfs identity validate b.json draft-b.fdx --revision b
```

Ambiguous or budget-unresolved revisions return pending decisions without publishing a snapshot. See the [public SDK](docs/guides/identity-sdk.md), [CLI reference](docs/guides/cli-and-mcp.md#semantic-identity-cli), and [independent identity benchmark](docs/identity-benchmark.md).

### Semantic revision

Compile the change between two identified revisions into a semantic patch, then apply it to its exact source revision, all or nothing. A drifted revision is refused with a list of conflicts.

```bash
rtfs revise compile draft-a.fountain draft-b.fdx --before-snapshot a.json --after-snapshot b.json -o a-to-b.patch.json
rtfs revise apply a-to-b.patch.json draft-a.fountain --snapshot a.json -o draft-b.json
```

The same pipeline is available from Python (`rtfs.core.revision`), the MCP tools `diff_v2`, `compile_patch_v2` and `apply_patch_v2`, and the `/v2/diff`, `/v2/identity/*` and `/v2/patch` HTTP endpoints. See the [semantic revision guide](docs/semantic-revision.md).

### AST v1 Async SDK (Frozen Backward-Compatible API)

```python
import asyncio
from rtfs import (
    MemoryCacheBackend,
    ScriptAggregator,
    compute_stats,
    export_fountain,
    export_json,
)


async def main() -> None:
    # Pass a CacheBackend instance, a URI string ("redis://localhost:6379/0"), or None
    cache = MemoryCacheBackend(default_ttl=3600)
    async with ScriptAggregator(cache=cache) as agg:
        results = await agg.search("The Matrix", allow_transcript=False)
        for item in results[:3]:
            print(f"{item.title} [{item.source}] score={item.score}")

        doc = await agg.get("The Matrix")
        fountain_text = export_fountain(doc)
        json_payload = export_json(doc)

        stats = compute_stats(doc)
        print(f"Scenes: {stats.total_scenes} | INT/EXT: {stats.int_ext_ratio}")
        for char in stats.top_characters[:5]:
            print(f"{char.character}: {char.dialogue_turns} turns, {char.word_count} words")


asyncio.run(main())
```

## Module Documentation & Examples

Detailed runnable examples for every package module live under [`docs/`](docs/README.md):

- **[Core Models, HTTP, Cache & Aggregator](docs/guides/core.md)**: Strict Pydantic v2 AST construction, DNS-pinned `HttpClient`, `CacheBackend` implementations (`disk://`, `redis://`, `memory://`, `none://`), `ScriptAggregator`, `filter_scenes`, and `parse_file`.
- **[Providers](docs/guides/providers.md)**: Direct provider usage (`ScriptSlugProvider`, `TVWritingProvider`, `IMSDbProvider`, `SubsLikeScriptProvider`), domain allowlists, stopword-safe title similarity, and custom provider authoring.
- **[Parsers](docs/guides/parsers.md)**: `PdfScreenplayParser` with dual-column simultaneous dialogue detection, `FdxParser` (Final Draft XML), `FountainParser`, `HtmlScreenplayParser`, and `TranscriptParser`.
- **[OCR & Scanned PDFs](docs/guides/ocr.md)**: `ScannedPdfError`, the `pyrtfs[ocr]` Tesseract adapter, `rtfs parse --ocr`, and custom `ocr_hook` implementations.
- **[Exporters & Analytics](docs/guides/exporters.md)**: `export_fountain` (`^` dual dialogue), `export_fdx` (`<DualDialogue>`), `export_json`, streaming `export_jsonl`, plain text, `compute_stats`, and production breakdowns.
- **[CLI & FastMCP Server](docs/guides/cli-and-mcp.md)**: Full CLI command cookbook (`search`, `get`, `parse`, `diff`, `view`, `breakdown`, `batch`, `cache`, `stats`, `schema`, `doctor`, `serve`, `mcp`) and programmatic `MCPService` usage.
- **[HTTP API Server](docs/guides/api.md)**: Optional `pyrtfs[api]` FastAPI server (`rtfs serve`) with `/health`, `/metrics`, `/search`, `/parse`, and `/stats` endpoints, API-key auth, and rate limiting.
- **[AI Agent Skill & MCP Setup](docs/guides/skills.md)**: Install the `rtfs` agent skill via `npx skills add AtaCanYmc/rtfs` or configure `claude_desktop_config.json`.
- **[Recipes](docs/guides/recipes.md)**: Copy-paste workflows for streaming JSONL corpora, `rtfs diff`, scanned PDF OCR hooks, and `rtfs.providers` plugins.
- **[Use Cases](docs/guides/use-cases.md)**: LLM context bounding, corpus pipelines, script doctoring, and self-hosted deployment patterns.
- **[Design System](DESIGN.md)**: The landing page and playground visual language: color tokens, type scale, layout, components, motion, accessibility, and voice.

## FAQ

### Why are transcripts excluded by default?

Subtitle transcripts lack scene headings, action paragraphs, parentheticals, and character modifiers. `rtfs` prioritizes shooting scripts and production drafts from `scriptslug`, `tvwriting`, and `imsdb`. Pass `--allow-transcript` or `allow_transcript=True` when a transcript is acceptable.

### How do I implement a custom cache backend?

Implement the six async methods of `CacheBackend` (`get`, `set`, `delete`, `clear`, `info`, `close`) operating on `bytes`, and pass your instance to `ScriptAggregator(cache=MyCustomCache())`. All Pydantic serialization uses JSON and base64 encoding at the provider boundary rather than `pickle`.

### Why is `rtfs` licensed under AGPL-3.0-or-later?

`rtfs` depends directly on PyMuPDF (`pymupdf`) for coordinate-based PDF extraction. PyMuPDF is distributed under the GNU Affero General Public License v3.0. Licensing `rtfs` under `AGPL-3.0-or-later` maintains full legal compliance with upstream copyleft terms.

## Development & Verification

Run the linter and unit test suite via `Makefile` or directly:

```bash
make help
make check
# or directly:
.venv/bin/ruff check .
.venv/bin/pytest -v
```

Other targets include `make bench` for parser and cache latency, `make docker-up` for the API stack, and `make bruno-test` for the default HTTP collection. The [API guide](docs/guides/api.md#authentication-and-rate-limit-checks) covers the separate Bruno authentication checks.

## Benchmarks (Measured)

Reproduce locally with `python scripts/benchmark.py` (Apple Silicon, Python 3.14):

| Parser / Cache | Latency | Result |
| :--- | :--- | :--- |
| `FountainParser` (dual dialogue) | `0.006 ms/doc` | `1 scene(s) OK` |
| `FdxParser` (Final Draft v5 XML) | `0.014 ms/doc` | `1 scene(s) OK` |
| `HtmlScreenplayParser` (IMSDb HTML) | `0.029 ms/doc` | `1 scene(s) OK` |
| `PdfScreenplayParser` (scanned PDF guard) | `0.749 ms/doc` | `ScannedPdfError OK` |
| `memory://` cache | `0.0002 ms` write / `0.0002 ms` read | In-memory |
| `disk://` (SQLite) cache | `0.1273 ms` write / `0.0323 ms` read | Persistent |

## License

Copyright (c) 2026 AtaCanYmc. Distributed under the [GNU Affero General Public License v3.0 or later](LICENSE).

<!-- mcp-name: io.github.AtaCanYmc/rtfs -->
