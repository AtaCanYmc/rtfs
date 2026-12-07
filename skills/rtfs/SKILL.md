---
name: rtfs
description: "Fetch, parse, diff, and analyze movie and TV screenplays via the rtfs CLI, Python SDK, or FastMCP server."
---

# rtfs

Use `rtfs` to search, fetch, parse, diff, and export movie and TV screenplays into structured JSON AST, JSONL, Fountain, or Final Draft (`.fdx`).

## When to Use

- Searching for a movie or TV screenplay across IMSDb, ScriptSlug, TVWriting, or SubsLikeScript.
- Parsing local `.pdf`, `.fdx`, `.fountain`, `.xml`, `.html`, or `.txt` scripts into structured scenes, dialogue, and action.
- Streaming `.jsonl` records for NLP/ML datasets or comparing two script drafts with `rtfs diff`.
- Generating production breakdowns (`rtfs breakdown`) or batch-exporting filmographies (`rtfs batch`).
- Querying bounded-context screenplay scenes via the FastMCP server (`rtfs mcp`).

## Prerequisites & Installation

Before running any `rtfs` command, verify it is available (`which rtfs` or `rtfs --version`). If `rtfs` is **not** installed on the device, **ask the user for confirmation before installing**, and offer the preferred method:

- `uv tool install "pyrtfs[all]"` (recommended)
- `pipx install "pyrtfs[all]"`
- `pip install "pyrtfs[all]"`
- `brew install AtaCanYmc/tap/rtfs`

## CLI Quick Reference

```bash
# Search across providers (human table or machine-readable --json)
rtfs search "Interstellar"
rtfs search "Interstellar" --json

# Fetch and export to JSON, Fountain, FDX, or JSONL
rtfs get "Interstellar" --format json --output interstellar.json
rtfs get "Succession" --character "KENDALL" --scene-range "1-10"
rtfs get "Arrival" --location "TENT" --source scriptslug
rtfs get "Breaking Bad" --allow-transcript --no-cache

# Parse a local file offline (supports .pdf, .fdx, .fountain, .xml, .html, .txt)
rtfs parse ./script.fountain --format fdx --output ./script.fdx
rtfs parse ./script.pdf --format jsonl --output ./corpus.jsonl
rtfs parse ./scanned_script.pdf --ocr --format json --output ./scanned.json

# Batch fetch, parse, and export from a queries file (one query/URL per line)
rtfs batch queries.txt --output-dir ./exports --format json --concurrency 3 --mermaid

# Production breakdown (locations, character continuity, ~1pg/min estimate)
rtfs breakdown ./script.pdf

# Compare two local drafts (scene headings and normalized dialogue)
rtfs diff draft_v1.fountain draft_v2.fdx

# Compute scene and character dialogue statistics
rtfs stats "Interstellar"

# Print ScriptDocument JSON Schema
rtfs schema

# Interactive TUI viewer, diagnostics, and cache management
rtfs view ./script.fountain
rtfs doctor --json
rtfs cache info
rtfs cache clear

# Start FastMCP server (stdio) or optional HTTP API (requires pyrtfs[api])
rtfs mcp --transport stdio
rtfs serve --host 127.0.0.1 --port 8000
```

## Python SDK

```python
import asyncio
from rtfs.core.client import RTFSClient


async def main() -> None:
    async with RTFSClient() as client:
        doc = await client.get_document("Arrival")
        print(doc.metadata.title, len(doc.scenes))


asyncio.run(main())
```

## MCP Resources, Tools & Prompts

- **Tools (12)**: `search_scripts`, `get_script_overview`, `get_scenes`, `search_dialogue`, `search_action`, `get_character_profile`, `get_script_stats`, `get_production_breakdown`, `parse_local_script`, `search_scenes_semantic`, `diff_scripts`, `list_providers`, `get_cache_info`.
- **Resources (6)**:
  - `rtfs://script/{source}/{slug}/fountain`
  - `rtfs://script/{source}/{slug}/overview`
  - `rtfs://script/{source}/{slug}/scenes/{offset}/{limit}`
  - `rtfs://script/{source}/{slug}/stats`
  - `rtfs://script/{source}/{slug}/breakdown`
  - `rtfs://schema/script-document`
- **Prompts (5)**: `script_coverage`, `table_read`, `shot_list`, `draft_comparison`, `character_study`.

## Companion Skills

Chain `rtfs` with these specialized skills depending on the user's goal:

- **`script-doctor`**: Studio coverage, pacing audit, dialogue polish, and structural critique.
- **`table-read`**: Interactive line-by-line table reads, character roleplay, and writers' room alt-takes.
- **`shot-list`**: Production breakdowns, stripboard location grouping, shot lists, and cast Day-Out-of-Days.
- **`draft-diff`**: Forensic comparison of two screenplay drafts with character talk-time and scene deltas.
- **`script-corpus`**: Multi-script JSONL dataset building and quantitative writer Style DNA analysis.
