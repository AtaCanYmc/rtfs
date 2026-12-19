# CLI & FastMCP Server (`rtfs.cli` & `rtfs.mcp`)

[← Back to Documentation Index](../README.md)

This guide covers `rtfs.cli.main` and `rtfs.mcp.server`.

## Table of Contents

- [1. CLI Cookbook (`rtfs.cli.main`)](#1-cli-cookbook-rtfsclimain)
  - [Search Providers](#search-providers-rtfs-search)
  - [Fetch, Filter & Export](#fetch-filter--export-rtfs-get)
  - [Offline Local File Parsing](#offline-local-file-parsing-rtfs-parse)
  - [Native AST v2 Format Conversion](#native-ast-v2-format-conversion-rtfs-convert)
  - [Offline Benchmark Evaluation](#offline-benchmark-evaluation-rtfs-benchmark)
  - [Concurrent Batch Export](#concurrent-batch-export-rtfs-batch)
  - [Cache Management](#cache-management-rtfs-cache)
  - [Script Analytics](#script-analytics-rtfs-stats)
  - [Draft Diff](#draft-diff-rtfs-diff)
  - [Production Breakdown](#production-breakdown-rtfs-breakdown)
  - [JSON Schema Export](#json-schema-export-rtfs-schema)
  - [HTTP API Server](#http-api-server-rtfs-serve)
  - [Start the FastMCP Server](#start-the-fastmcp-server-rtfs-mcp)
- [2. Programmatic FastMCP Server & `MCPService` (`rtfs.mcp.server`)](#2-programmatic-fastmcp-server--mcpservice-rtfsmcpserver)

## 1. CLI Cookbook (`rtfs.cli.main`)

| Command | Purpose | Mode |
| :--- | :--- | :--- |
| `rtfs search` | Search providers and rank screenplay candidates (`--json`) | Online |
| `rtfs get` | Fetch, parse, filter, and export a screenplay | Online |
| `rtfs parse` | Parse a local `.pdf`, `.fdx`, `.fountain`, `.xml`, `.html`, or `.txt` file | Offline |
| `rtfs batch` | Batch fetch, parse, and export queries from a file | Online |
| `rtfs stats` | Compute scene, INT/EXT, and character dialogue analytics (`--json`) | Online / Offline |
| `rtfs diff` | Compare two local scripts at scene and dialogue level (`--watch`) | Offline |
| `rtfs breakdown` | Export production breakdown (locations, continuity, `~1pg/min`, `--json`, `--watch`) | Offline |
| `rtfs export` | Render a local screenplay into a formatted US Letter PDF (`--pdf`) | Offline |
| `rtfs convert` | Convert local screenplay (`json\|fountain\|fdx\|txt`) with `--ast-version 1\|2`, `--strict`, `--losses-json` | Offline |
| `rtfs benchmark` | Run offline benchmark corpus (`run`) or compare against baselines (`compare`) | Offline |
| `rtfs patch` | Generate revision-color `ScreenplayPatch` JSON (`--color Blue\|Pink\|Yellow\|Green`) | Offline |
| `rtfs schema` | Print canonical `ScriptDocument` JSON Schema | Offline |
| `rtfs view` | Open interactive Textual screenplay viewer (`pyrtfs[tui]`) | Offline |
| `rtfs serve` | Start FastAPI HTTP server (`pyrtfs[api]`) | Online / Offline |
| `rtfs mcp` | Start FastMCP server (`pyrtfs[mcp]`) | Online / Offline |
| `rtfs doctor` | Check Python, cache backend, optional extras, and `tesseract` (`--json`) | Offline |
| `rtfs cache` | Inspect (`info`) or clear (`clear`) the script cache | Offline |

### Search Providers (`rtfs search`)

```bash
# Search all screenplay providers (Script Slug, TV Writing, IMSDb)
rtfs search "The Matrix"
rtfs search "The Matrix" --json

# Restrict to a single provider
rtfs search "Breaking Bad" --source tvwriting

# Include fallback subtitle transcripts from SubsLikeScript
rtfs search "Chernobyl" --allow-transcript
```

### Fetch, Filter & Export (`rtfs get`)

```bash
# Export to Fountain, JSON, streaming JSONL, plain text, or Final Draft (.fdx)
rtfs get "The Matrix" --format fountain --output matrix.fountain
rtfs get "The Matrix" --format json --output matrix.json
rtfs get "The Matrix" --format jsonl --output matrix.jsonl
rtfs get "The Matrix" --format fdx --output matrix.fdx

# Emit character interaction and pacing Mermaid diagrams
rtfs get "The Matrix" --mermaid

# Interactive prompt: view ranked table on stderr and pick candidate index
rtfs get "The Matrix" --interactive --format fountain

# Scene-level filtering (AND combination of character, location, and 1-indexed scene range)
rtfs get "The Matrix" \
  --character "MORPHEUS" \
  --location "NEBUCHADNEZZAR" \
  --scene-range "1-40" \
  --format fountain
```

### Offline Local File Parsing (`rtfs parse`)

```bash
# Parse a local PDF, FDX, HTML, Fountain, or TXT screenplay without network calls
rtfs parse ./shooting_script.pdf --format fdx --output shooting_script.fdx
rtfs parse ./draft.fdx --format json --character "TRINITY" --scene-range "1-10"

# Stream one JSON element per line for corpora and embeddings
rtfs parse ./draft.fountain --format jsonl --output draft.jsonl

# OCR a scanned PDF with Tesseract (requires pyrtfs[ocr])
rtfs parse ./scanned.pdf --ocr --format fountain --output scanned.fountain
```

### Native AST v2 Format Conversion (`rtfs convert`)

Convert local screenplays between `json`, `fountain`, `fdx`, and `txt` using AST v1 (default) or native AST v2 (`--ast-version 2`) without `v2_to_v1()` projection:

```bash
# Convert using native AST v2 and write to file
rtfs convert ./draft.fountain --ast-version 2 --format fdx --output draft.fdx

# Emit machine-readable ExportLoss JSON on stderr while writing converted output to stdout
rtfs convert ./draft.fdx --ast-version 2 --format fountain --losses-json > draft.fountain

# Fail with exit code 3 if semantic losses would occur
rtfs convert ./draft.fountain --ast-version 2 --format fdx --strict --output draft.fdx
```

### Offline Benchmark Evaluation (`rtfs benchmark`)

Run the versioned screenplay benchmark corpus (`v4.0.0`, 29 fixtures) offline and compare against committed baselines:

```bash
# Run all 3 evaluation modes
rtfs benchmark run --ast-version 1 --output report-v1.json
rtfs benchmark run --ast-version 2 --output report-v2.json
rtfs benchmark run --ast-version 2 --require-native --output report-v2-native.json

# Compare against corpus-v4 baseline (fails if any metric drops > 0.02)
rtfs benchmark compare benchmarks/baselines/corpus-v4/ast-v2-native-only.json report-v2-native.json --max-drop 0.02
```

### Concurrent Batch Export (`rtfs batch`)

Create a `queries.txt` file (`#` comments and blank lines are skipped):

```text
# Sci-Fi Corpus
The Matrix
Arrival
https://imsdb.com/scripts/Inception.html
```

Run batch export with bounded concurrency:

```bash
rtfs batch queries.txt --output-dir ./corpus --format json --concurrency 3
```

### Cache Management (`rtfs cache`)

```bash
# Inspect active cache backend, location, entry count, and byte size
rtfs cache info
rtfs cache info --format json
rtfs cache info --cache-url "redis://localhost:6379/0"

# Clear all cached entries
rtfs cache clear
rtfs cache clear --cache-url "disk:///tmp/rtfs-cache"
```

### Script Analytics (`rtfs stats`)

```bash
rtfs stats "The Matrix"

# Add character interaction and scene pacing Mermaid diagrams
rtfs stats "The Matrix" --mermaid
```

### Draft Diff (`rtfs diff`)

Compare two local drafts at the scene and normalized dialogue level:

```bash
rtfs diff ./draft_v1.fountain ./draft_v2.fdx
```

The command prints a unified diff of scene headings and dialogue turns. Identical drafts print a no-differences notice on stderr.

### Production Breakdown (`rtfs breakdown`)

Print a JSON production breakdown with locations, characters, per-scene INT/EXT flags, and an estimated runtime:

```bash
rtfs breakdown ./matrix.fountain > breakdown.json
```

### JSON Schema Export (`rtfs schema`)

Print the `ScriptDocument` JSON Schema for downstream validation and structured-output consumers:

```bash
rtfs schema > schema.json
```

### HTTP API Server (`rtfs serve`)

Start the optional FastAPI server with API-key auth, a sliding-window rate limiter, and Prometheus metrics:

```bash
pip install "pyrtfs[api]"
rtfs serve --host 127.0.0.1 --port 8000 --cache-url "redis://localhost:6379/0"
```

Endpoint and environment details live in [HTTP API Server](api.md).

### Start the FastMCP Server (`rtfs mcp`)

```bash
# Default stdio transport for Claude Desktop, Cursor, and Claude Code
rtfs mcp --transport stdio

# SSE transport on a custom port with Redis caching
rtfs mcp --transport sse --host 127.0.0.1 --port 8000 --cache-url "redis://localhost:6379/0"
rtfs mcp --transport streamable-http --allowed-root ./scripts
```

## 2. Programmatic FastMCP Server & `MCPService` (`rtfs.mcp.server`)

![rtfs Progressive-Disclosure MCP Sequence](../diagrams/mcp-sequence.svg)

`MCPService` provides progressive-disclosure screenplay exploration for AI agents and caches parsed `ScriptDocument` ASTs both in-process and in the configured `CacheBackend` so sequential tool calls never re-download or re-parse the same script.

```python
import asyncio
from rtfs.core.aggregator import ScriptAggregator
from rtfs.mcp.server import (
    MCPService,
    get_scenes,
    get_script_overview,
    get_script_stats,
    search_dialogue,
    search_scripts,
)


async def main() -> None:
    agg = ScriptAggregator(cache="memory://")
    service = MCPService(aggregator=agg)

    # 1. Search available scripts
    hits = await search_scripts("The Matrix", limit=5, service=service)
    print("Search hits:", len(hits))

    # 2. Fetch compact structural overview (metadata, top 15 characters, full scene_index)
    overview = await get_script_overview("The Matrix", service=service)
    print(f"Total scenes: {overview['total_scenes']}")
    print("First 3 scenes:", overview["scene_index"][:3])

    # 3. Fetch a bounded range of scenes (hard-capped at MAX_SCENE_RANGE = 10 scenes per call)
    fountain_slice = await get_scenes(
        "The Matrix",
        start_scene=1,
        end_scene=3,
        format="fountain",
        service=service,
    )
    print(fountain_slice[:300])

    # Export a scene slice as Final Draft .fdx XML or JSON
    fdx_slice = await get_scenes(
        "The Matrix",
        start_scene=1,
        end_scene=2,
        format="fdx",
        service=service,
    )
    assert "<FinalDraft" in str(fdx_slice)

    # 4. Filter dialogue turns by character name and/or keyword
    lines = await search_dialogue(
        "The Matrix",
        character="MORPHEUS",
        keyword="real",
        limit=10,
        service=service,
    )
    for turn in lines:
        print(f"[Scene {turn['scene_number']}] {turn['character']}: {turn['lines']}")

    # 5. Compute full scene and character statistics
    stats = await get_script_stats("The Matrix", service=service)
    print("INT/EXT ratio:", stats["int_ext_ratio"])

    await service.close()


asyncio.run(main())
```

## Semantic Scene Search (`search_scenes_semantic`)

Install the optional semantic extra (`fastembed`):

```bash
pip install "pyrtfs[semantic]"
```

The FastMCP server exposes `search_scenes_semantic(query_or_url, query, top_k=5)` (capped at 10 scenes per call) to retrieve conceptually matching scenes without loading the full script into context.

## Interactive Terminal Viewer (`rtfs view`)

Install the optional TUI extra (`textual`):

```bash
pip install "pyrtfs[tui]"
```

Browse scenes with the keyboard, highlight a specific character's dialogue, and optionally inspect a side-by-side diff:

```bash
rtfs view ./draft_v1.fountain --character ALICE --diff ./draft_v2.fdx
```

## FastMCP Tool & Resource Examples

```python
from rtfs.mcp.server import create_mcp_server

mcp = create_mcp_server(cache_url="disk://~/.cache/rtfs")
```

Example tool calls from an MCP client:

```json
{
  "tool": "get_script_overview",
  "arguments": { "query_or_url": "The Matrix" }
}
```

```json
{
  "tool": "search_scenes_semantic",
  "arguments": {
    "query_or_url": "The Matrix",
    "query": "training simulation fight",
    "top_k": 5
  }
}
```

```json
{
  "tool": "diff_scripts",
  "arguments": {
    "query_or_url_a": "scriptslug:dune-2021",
    "query_or_url_b": "imsdb:Dune"
  }
}
```

Example resource URIs:

- `rtfs://script/scriptslug/the-matrix-1999/fountain`
- `rtfs://script/scriptslug/the-matrix-1999/scenes/0/10`
- `rtfs://script/scriptslug/the-matrix-1999/stats`

## Environment Diagnostics (`rtfs doctor`)

Inspect Python version, `RTFS_CACHE_URL`, installed optional extras (`mcp`, `redis`, `api`, `ocr`, `semantic`, `tui`), and `tesseract` binary availability:

```bash
rtfs doctor
```

## MCP Registry (`server.json`)

The repository includes [`server.json`](../../server.json) (`io.github.atacanymc/rtfs`) for one-click discovery in the official MCP Registry, Smithery, and Glama (`uvx --python 3.12 --with "pyrtfs[mcp]" pyrtfs mcp`).

## Semantic identity CLI

The identity group accepts local Fountain, FDX, HTML, text transcript, and PDF files supported by the native AST v2 parsers. A `.json` input must be a native AST v2 export. These are offline commands.

| Command | Arguments and options |
| --- | --- |
| `rtfs identity fingerprint` | `DOCUMENT [--profile strict\|tolerant] [--aliases FILE]` |
| `rtfs identity match` | `BASE TARGET [--aliases FILE]` |
| `rtfs identity init` | `DOCUMENT --lineage NAME --revision NAME -o SNAPSHOT [--aliases FILE] [--force]` |
| `rtfs identity advance` | `SNAPSHOT BASE TARGET --revision NAME -o OUTPUT [--decisions FILE] [--report FILE] [--aliases FILE] [--force]` |
| `rtfs identity validate` | `SNAPSHOT DOCUMENT [--lineage NAME] [--revision NAME]` |
| `rtfs identity benchmark run` | `[--manifest FILE] [--split development\|evaluation] [-o JSON] [--markdown FILE] [--force]` |
| `rtfs identity benchmark compare` | `BASELINE CURRENT` |

Aliases are a UTF-8 JSON object such as `{"Robert":"Bob"}`. They require the tolerant profile. Use the same alias policy when initializing and advancing snapshots. `match` exposes unmatched, ambiguous, and unresolved occurrences separately. An unmatched occurrence can participate in a split or merge candidate.

From a checkout, this workflow advances a Fountain revision to an independently authored FDX revision:

```bash
rtfs identity fingerprint tests/fixtures/identity/kettle.fountain --profile tolerant
rtfs identity init tests/fixtures/identity/kettle.fountain --lineage kettle --revision a -o kettle-a.json
rtfs identity advance kettle-a.json tests/fixtures/identity/kettle.fountain tests/fixtures/identity/kettle.fdx --revision b -o kettle-b.json
rtfs identity validate kettle-b.json tests/fixtures/identity/kettle.fdx --revision b
```

To continue back to Fountain, pass `kettle-b.json`, the same FDX file as the exact base, and the new Fountain draft as target. Keep any source file or exported AST needed to validate its snapshot. Copying a source screenplay to a different path can change parser provenance even when its text is identical.

### Pending decisions and persistence

A pending advance emits its `context_key` and `pending` groups in JSON. Use the reported occurrence objects verbatim. Submit a JSON array of decisions with `--decisions` on the same revision pair. For example, if the report identifies split candidate 0 and you want new scene IDs, use this shape, with the actual context key from stdout:

```json
[
  {
    "kind": "accept_transformation",
    "context_key": "replace-with-the-reported-64-character-context-key",
    "candidate_index": 0,
    "replace_anchor": true
  }
]
```

Omit `replace_anchor` if the decision does not displace a confirmed anchor. Supply the reported scene occurrence as `continuation` to keep one scene ID. For a split it must be a target scene. For a merge it must be a base scene. Use `reject_transformation` for unwanted candidates and `accept`, `reject`, `add`, or `delete` for occurrence decisions. [Decision scope and constraints](../semantic-identity.md#staged-decisions)

Machine results go to stdout as JSON and diagnostics go to stderr. With `--report`, detailed evidence can also be saved as UTF-8 JSON. A finalized advance validates and writes the snapshot using a temporary file in the destination directory. Existing outputs are protected unless `--force` is supplied. Creating an output without replacement uses an exclusive hard link, so the filesystem must support hard links for that operation. With `--force`, the final move is an atomic replacement on the same filesystem. Pending or invalid input leaves snapshot files untouched. A detailed report is written before snapshot publication and describes resolution evidence. The stdout status `finalized` confirms publication. An I/O failure at the publication step can leave a resolved evidence report without a new snapshot.

| Exit code | Meaning |
| ---: | --- |
| 0 | Operation completed. |
| 2 | Invalid arguments, screenplay, decisions, report, or output path. |
| 3 | Explicit decisions remain pending. |
| 4 | Invalid snapshot or incompatible document, revision, lineage or matching policy. |
| 5 | Identity benchmark regression or hard-integrity failure. |

## Semantic revision CLI

The revise group diffs revisions, compiles semantic patches and applies them. Inputs are the same files as the identity group, and snapshots come from `rtfs identity init` and `advance`. See the [semantic revision guide](../semantic-revision.md#revision-surfaces-milestone-19d).

| Command | Arguments |
| --- | --- |
| `rtfs revise diff` | `BASE TARGET [--before-snapshot FILE --after-snapshot FILE]` |
| `rtfs revise compile` | `BASE TARGET --before-snapshot FILE --after-snapshot FILE -o PATCH [--force]` |
| `rtfs revise apply` | `PATCH DOCUMENT --snapshot FILE -o OUTPUT [-f json\|fountain\|fdx\|txt] [--strict] [--force]` |

```bash
rtfs identity init draft-a.fountain --lineage pilot --revision a -o a.json
rtfs identity advance a.json draft-a.fountain draft-b.fountain --revision b -o b.json
rtfs revise compile draft-a.fountain draft-b.fountain --before-snapshot a.json --after-snapshot b.json -o a-to-b.patch.json
rtfs revise apply a-to-b.patch.json draft-a.fountain --snapshot a.json -o draft-b.rebuilt.fountain -f fountain
```

Results go to stdout as JSON. `compile` and `apply` publish their output atomically and protect existing files and inputs unless `--force` is supplied. Applying to a document that is already the patch target succeeds with status `already_applied`.

| Exit code | Meaning |
| ---: | --- |
| 0 | Operation completed. |
| 2 | Invalid arguments, document, patch, format or output path. |
| 4 | Invalid snapshot, or a snapshot that does not bind the supplied document. |
| 6 | The document is not the patch's exact source revision. The JSON lists `conflicts`. |
| 7 | `--strict` rejected a lossy Fountain, FDX or TXT rendering. The JSON lists `losses`. |

The MCP server exposes the same pipeline as `diff_v2`, `identity_init_v2`, `identity_advance_v2`, `compile_patch_v2` and `apply_patch_v2`. They take AST v2 JSON documents, snapshots and patches as JSON strings or objects. They never touch the filesystem, so `--read-only` keeps them. Failures are returned as `{"status", "code", "error"}` objects, with `conflicts` for a mismatched revision, instead of raising.

[Python SDK](identity-sdk.md) · [Identity benchmarks](../identity-benchmark.md)
