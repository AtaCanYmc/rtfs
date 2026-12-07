# rtfs Documentation

[Back to root README](../README.md)

`rtfs` (`pyrtfs`) is an async Python 3.11+ CLI, SDK, FastMCP server, and optional FastAPI service for fetching and parsing screenplays into a strict Pydantic v2 `ScriptDocument` AST.

## System Architecture

```mermaid
flowchart LR
    A["Providers & Local Files<br/>IMSDb, ScriptSlug, TVWriting, SubsLikeScript<br/>.pdf .fdx .fountain .xml .html .txt"] --> B["Parsers<br/>PyMuPDF x0, Expat FDX, Fountain<br/>HTML, Transcript, Tesseract OCR"]
    B --> C["ScriptDocument AST<br/>Pydantic v2 (strict=True)<br/>Scene, Action, Dialogue, Transition"]
    C --> D["Interfaces<br/>Typer CLI, Python SDK, FastMCP<br/>FastAPI HTTP, Pyodide Playground"]
    C --> E["Exporters<br/>JSON, JSONL, Fountain, FDX<br/>TXT, Stats, Breakdown"]
```

## Quick Navigation by Role

| Role | Start Here |
| :--- | :--- |
| Screenwriters & Filmmakers | [CLI & MCP](cli-and-mcp.md), [Examples](examples.md), [Use Cases](use-cases.md) |
| AI & Agent Builders | [AI Agent Skill & MCP](skills.md), [CLI & MCP](cli-and-mcp.md), [llms.txt](llms.txt) |
| ML & NLP Engineers | [Exporters](exporters.md), [Recipes](recipes.md), [OCR & Scanned PDFs](ocr.md) |
| Backend & Plugin Engineers | [Core Architecture](core.md), [HTTP API Server](api.md), [Plugin Developer Kit](plugin-kit.md) |

## Core & Architecture

| Guide | Scope |
| :--- | :--- |
| [Core Architecture](core.md) | `RTFSClient`, `ScriptAggregator`, Pydantic v2 AST models, caching, and SSRF/DNS-pinning security. |
| [Parsers](parsers.md) | `PdfScreenplayParser` (dual-column & OCR hook), `FdxParser`, `FountainParser`, `HtmlScreenplayParser`, and `TranscriptParser`. |
| [OCR & Scanned PDFs](ocr.md) | `ScannedPdfError`, `pyrtfs[ocr]` (`tesseract_ocr_hook`), `rtfs parse --ocr`, and custom OCR hooks. |
| [Providers](providers.md) | Built-in sources (`imsdb`, `scriptslug`, `tvwriting`, `subslikescript`) and `rtfs.providers` entry-point plugins. |
| [Exporters](exporters.md) | JSON, streaming JSONL, Fountain, Final Draft (`.fdx`), plain text, and character-normalized analytics. |

## Interfaces & Integrations

| Guide | Scope |
| :--- | :--- |
| [CLI & MCP](cli-and-mcp.md) | Typer CLI commands (`search`, `get`, `parse`, `batch`, `stats`, `diff`, `breakdown`, `mcp`, `serve`) and FastMCP tools/resources. |
| [HTTP API Server](api.md) | Optional `pyrtfs[api]` FastAPI server (`rtfs serve`), endpoints, API-key auth, rate limiting, and deployment. |
| [AI Agent Skill & MCP](skills.md) | `npx skills` installation, included skill suite, manual symlinks, and `claude_desktop_config.json` setup. |
| [Plugin Developer Kit](plugin-kit.md) | Single-file `BaseProvider` template and 15-minute `rtfs.providers` guide. |
| [Live Web Playground](playground.html) | Client-side Pyodide WASM playground for `.fountain`, `.fdx`, and `.txt` scripts. |

## Workflows & Reference

| Guide | Scope |
| :--- | :--- |
| [Recipes](recipes.md) | Copy-paste workflows for ML/NLP JSONL corpora, OCR hooks, draft diffing, and custom provider plugins. |
| [Examples](examples.md) | Verified CLI command runs and outputs for JSONL, FDX conversion, and `rtfs diff`. |
| [Use Cases & Best Practices](use-cases.md) | Recommended architectures, LLM context bounding, caching, and corpus tips. |
| [llms.txt](llms.txt) | Machine-readable repository summary and documentation index for LLM agents. |

## Environment Variables

| Variable | Default | Scope | Description |
| :--- | :--- | :--- | :--- |
| `RTFS_CACHE_URL` | `disk://~/.cache/rtfs` | CLI, SDK, MCP, API | Cache backend URI (`disk://`, `redis://`, `rediss://`, `memory://`, `none://`). |
| `RTFS_API_KEYS` | Unset (open) | HTTP API (`rtfs serve`) | Comma-separated API keys for `X-API-Key` / `Authorization: Bearer` auth. |
| `API_KEYS` | Unset (open) | HTTP API (`rtfs serve`) | Fallback alias for `RTFS_API_KEYS`. |
| `RTFS_RATE_LIMIT` | `60` | HTTP API (`rtfs serve`) | Sliding-window request limit per client key/IP per minute. |
| `RTFS_MCP_ALLOWED_ROOTS` | Unset (unrestricted) | MCP (`rtfs mcp`) | Path-separated allowed root directories for local script parsing. |

## Distribution & Release Channels

| Channel | Identifier | Automation |
| :--- | :--- | :--- |
| PyPI | `pyrtfs` | OIDC Trusted Publishing with PEP 740 build attestations |
| Official MCP Registry | `io.github.atacanymc/rtfs` | `server.json` synced via Release Please and published via OIDC |
| Homebrew Tap | `AtaCanYmc/tap/rtfs` | Formula bumped automatically on tagged releases |
| Wheel Verification | `tests/test_wheel_contents.py` | Verifies `py.typed` and `rtfs/mcp/templates/*.j2` in built wheels |
