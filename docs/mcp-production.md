# RTFS Production MCP Server Guide

[![MCP transport and filesystem settings control access, and per-request budgets constrain returned screenplay context.](diagrams/mcp-boundaries.svg)](diagrams/mcp-boundaries.html)

## Supported Transports & Security Defaults

- **Local `stdio`** (`rtfs mcp`): Intended for local desktop clients (Claude Desktop, Cursor, Antigravity). Supports local file parsing when `allowed_roots` is configured or unrestricted locally.
- **Hosted `sse` / `streamable-http`** (`create_mcp_server(host="0.0.0.0", ...)`): Automatically enables `read_only=True` for non-loopback hosts, blocking all local filesystem access including indirect `_resolve_document()` calls and `rtfs://` resources.

## Context & Response Budgets

- `get_scenes` caps scene ranges at `MAX_SCENE_RANGE = 10`.
- `get_scenes_paginated` adds cursor pagination (`next_cursor`, `has_more`) and enforces `DEFAULT_MAX_RESPONSE_BYTES = 65536` (64 KiB) with `truncated` metadata.
- `get_parse_diagnostics` exposes AST v2 schema version and validation diagnostics.

## Registry (`server.json`)

- `server.json` targets `pyrtfs` via `uvx` over `stdio` with `RTFS_CACHE_URL`.
