# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`AGENTS.md` is the single source of truth for setup, commands, CI gates, layout, invariants, and
testing rules. It is imported below; do not duplicate its rules here. If `AGENTS.md` and other docs
disagree, trust `AGENTS.md`, then `.github/workflows/`, then the code.

@AGENTS.md

## Big-picture flow

- Every surface (CLI `cli/main.py`, MCP `mcp/service.py`, HTTP API `api/server.py`) is a thin
  wrapper over the same core: `RTFSClient` / `ScriptAggregator` in `core/`. Put behavior in the
  core, not in a surface.
- Remote path: providers `search` → `ScriptAggregator` ranks candidates (title similarity +
  `SOURCE_PRIORITY_BONUS`) → provider `fetch_raw` returns a `RawScript` (via `HttpClient` and the
  cache) → a parser chosen by `content_type` produces a `ScriptDocument` (v1) or `ParseResult` (v2)
  → exporters render it.
- Local path: `parse_file` / `parse_file_v2` in `core/aggregator.py` pick a parser by file
  extension and never touch providers or the network.
- The browser playground (`docs/playground*.{html,js}`) runs the same Python parsers inside
  Pyodide through `packages/parser-wasm`, which is why the parser and exporter modules must stay
  importable without PDF, network, or optional dependencies.

## Docs site

Visual changes to `docs/index.html`, `docs/playground.html`, or `docs/assets/docs.css` follow
`DESIGN.md`. Tokens live as CSS variables and in the Tailwind CDN config of the two HTML pages, and
as CSS variables in `docs.css`; change every copy.
