# rtfs Documentation

[Back to root README](../README.md)

`rtfs` (`pyrtfs`) is an async Python 3.11+ CLI, SDK, FastMCP server, and optional FastAPI service for fetching and parsing screenplays into a strict Pydantic v2 `ScriptDocument` AST.

## System Architecture

![rtfs System Architecture](diagrams/architecture.svg)

## Quick Navigation by Role

| Role | Start Here |
| :--- | :--- |
| Screenwriters & Filmmakers | [CLI & MCP](guides/cli-and-mcp.md), [Examples](guides/examples.md), [Use Cases](guides/use-cases.md) |
| AI & Agent Builders | [AI Agent Skill & MCP](guides/skills.md), [CLI & MCP](guides/cli-and-mcp.md), [llms.txt](llms.txt) |
| ML & NLP Engineers | [Exporters](guides/exporters.md), [Recipes](guides/recipes.md), [OCR & Scanned PDFs](guides/ocr.md) |
| Backend & Plugin Engineers | [Core Architecture](guides/core.md), [HTTP API Server](guides/api.md), [Plugin Developer Kit](guides/plugin-kit.md) |

## Core & Architecture

| Guide | Scope |
| :--- | :--- |
| [Core Architecture](guides/core.md) | `RTFSClient`, `ScriptAggregator`, Pydantic v2 AST models, caching, and SSRF/DNS-pinning security. |
| [Semantic Revision Diff](semantic-revision.md) | Native AST v2 change reports, persistent identity, revision lineage, and a Fountain example. |
| [Parsers](guides/parsers.md) | `PdfScreenplayParser` (dual-column & OCR hook), `FdxParser`, `FountainParser`, `HtmlScreenplayParser`, and `TranscriptParser`. |
| [OCR & Scanned PDFs](guides/ocr.md) | `ScannedPdfError`, `pyrtfs[ocr]` (`tesseract_ocr_hook`), `rtfs parse --ocr`, and custom OCR hooks. |
| [Providers](guides/providers.md) | Built-in sources (`imsdb`, `scriptslug`, `tvwriting`, `subslikescript`) and `rtfs.providers` entry-point plugins. |
| [Exporters](guides/exporters.md) | JSON, streaming JSONL, Fountain, Final Draft (`.fdx`), plain text, and character-normalized analytics. |

## Interfaces & Integrations

| Guide | Scope |
| :--- | :--- |
| [CLI & MCP](guides/cli-and-mcp.md) | Typer CLI commands (`search`, `get`, `parse`, `batch`, `stats`, `diff`, `breakdown`, `mcp`, `serve`) and FastMCP tools/resources. |
| [HTTP API Server](guides/api.md) | Optional `pyrtfs[api]` FastAPI server (`rtfs serve`), endpoints, API-key auth, rate limiting, and deployment. |
| [AI Agent Skill & MCP](guides/skills.md) | `npx skills` installation, included skill suite, manual symlinks, and `claude_desktop_config.json` setup. |
| [Plugin Developer Kit](guides/plugin-kit.md) | Single-file `BaseProvider` template and 15-minute `rtfs.providers` guide. |
| [Live Web Playground](playground.html) | Client-side Pyodide WASM playground for `.fountain`, `.fdx`, and `.txt` scripts. |
| [`rtfs-parser-wasm`](../packages/parser-wasm/README.md) | Zero-backend WebAssembly (Pyodide) npm package for browser editors. |
| [Provider Index](providers-index.json) | Signed community provider registry (`CommunityProviderIndex`). |

## Workflows & Reference

| Guide | Scope |
| :--- | :--- |
| [Recipes](guides/recipes.md) | Copy-paste workflows for ML/NLP JSONL corpora, OCR hooks, draft diffing, and custom provider plugins. |
| [Examples](guides/examples.md) | Verified CLI command runs and outputs for JSONL, FDX conversion, and `rtfs diff`. |
| [Use Cases & Best Practices](guides/use-cases.md) | Recommended architectures, LLM context bounding, caching, and corpus tips. |
| [Quick Start](quickstart.md) | 5-minute Python SDK and MCP setup, error catalog, and demo sequence. |
| [Parser Capability Matrix](parser-capability-matrix.md) | Feature support and security guards across Fountain, FDX, PDF, HTML, and Transcript. |
| [Production MCP Guide](mcp-production.md) | Transport security defaults, response byte budgets, and `server.json` configuration. |
| [AST v2 ADR](adr-ast-v2.md) | Architecture decision record for `ScriptDocumentV2` ([`schema.v2.json`](schema.v2.json)). |
| [llms.txt](llms.txt) | Machine-readable repository summary and documentation index for LLM agents. |

## Environment Variables

| Variable | Default | Scope | Description |
| :--- | :--- | :--- | :--- |
| `RTFS_CACHE_URL` | `disk://~/.cache/rtfs` | CLI, SDK, MCP, API | Cache backend URI (`disk://`, `redis://`, `rediss://`, `memory://`, `none://`). |
| `RTFS_API_KEYS` | Unset (open) | HTTP API (`rtfs serve`) | Comma-separated API keys for `X-API-Key` / `Authorization: Bearer` auth. |
| `API_KEYS` | Unset (open) | HTTP API (`rtfs serve`) | Fallback alias for `RTFS_API_KEYS`. |
| `RTFS_RATE_LIMIT` | `60` | HTTP API (`rtfs serve`) | Sliding-window request limit per client key/IP per minute. |
| `RTFS_MCP_ALLOWED_ROOTS` | Unset (unrestricted) | MCP (`rtfs mcp`) | Path-separated allowed root directories for local script parsing. |
| `RTFS_METRICS_PUBLIC` | `true` | HTTP API (`rtfs serve`) | Set to `false` to require API-key auth and rate limiting on `/metrics`. |

## Distribution & Release Channels

| Channel | Identifier | Automation |
| :--- | :--- | :--- |
| PyPI | `pyrtfs` | OIDC Trusted Publishing with PEP 740 build attestations |
| Official MCP Registry | `io.github.atacanymc/rtfs` | `server.json` synced via Release Please and published via OIDC |
| Homebrew Tap | `AtaCanYmc/tap/rtfs` | Formula bumped automatically on tagged releases |
| Wheel Verification | `tests/test_wheel_contents.py` | Verifies `py.typed` and `rtfs/mcp/templates/*.j2` in built wheels |
