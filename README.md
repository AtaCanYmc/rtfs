<div align="center">
  <img src="https://raw.githubusercontent.com/AtaCanYmc/rtfs/main/assets/logo.svg" alt="rtfs logo" width="120" height="120" />
  <h1>rtfs</h1>
  <p><strong>Turn screenplays into structured data.</strong></p>

[![CI](https://github.com/AtaCanYmc/rtfs/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/rtfs/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/AtaCanYmc/rtfs/graph/badge.svg)](https://codecov.io/gh/AtaCanYmc/rtfs)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/AtaCanYmc/rtfs/badge)](https://scorecard.dev/viewer/?uri=github.com/AtaCanYmc/rtfs)
[![PyPI](https://img.shields.io/pypi/v/pyrtfs.svg)](https://pypi.org/project/pyrtfs/)
[![npm](https://img.shields.io/npm/v/rtfs-parser-wasm?label=npm%20wasm)](https://www.npmjs.com/package/rtfs-parser-wasm)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](https://github.com/AtaCanYmc/rtfs/blob/main/LICENSE)

[Docs](https://atacanymc.github.io/rtfs/docs.html) · [Quick start](https://atacanymc.github.io/rtfs/quickstart.html) · [Playground](https://atacanymc.github.io/rtfs/playground.html) · [Roadmap](https://github.com/AtaCanYmc/rtfs/blob/main/ROADMAP.md) · [60-second video](https://youtu.be/6BLcMkF6yAY)

</div>

`rtfs` reads PDF, Final Draft, Fountain, HTML, and transcript files and returns typed scenes, action, and dialogue. Use it to build a corpus, convert a script, compare two drafts, or give an AI agent a screenplay one scene at a time. It runs as a CLI, a Python library, an MCP server, an HTTP API, and in the browser.

![Terminal recording of rtfs search, stats, and JSON export](https://raw.githubusercontent.com/AtaCanYmc/rtfs/main/assets/demo.gif)

## Install

```bash
uv tool install --python 3.12 pyrtfs    # or: pip install pyrtfs
brew install AtaCanYmc/tap/rtfs         # macOS and Linux
```

Python 3.11 or newer. The package is `pyrtfs`; the command and the import are `rtfs`. Optional features are extras:

| Extra | Adds |
| :--- | :--- |
| `pyrtfs[mcp]` | MCP server (`rtfs mcp`) |
| `pyrtfs[api]` | HTTP API (`rtfs serve`) |
| `pyrtfs[ocr]` | Scanned PDFs (`rtfs parse --ocr`). Also needs the `tesseract` binary. |
| `pyrtfs[semantic]` | Scene search by meaning |
| `pyrtfs[tui]` | Terminal reader (`rtfs view`) |
| `pyrtfs[redis]` | Redis cache |
| `pyrtfs[all]` | All of the above |

## See it work

Save this as `diner.fountain`:

```fountain
Title: Diner
Author: Jane Doe

INT. DINER - NIGHT

Rain taps the window.

ALICE
(quietly)
Did you bring the drive?

BOB ^
Right here.
```

Parse it. Local files never touch the network:

```bash
rtfs parse diner.fountain --format jsonl
```

```json
{"title": "Diner", "source": "local", "scene_number": 1, "heading": "INT. DINER - NIGHT", "element_index": 0, "type": "action", "text": "Rain taps the window."}
{"title": "Diner", "source": "local", "scene_number": 1, "heading": "INT. DINER - NIGHT", "element_index": 1, "type": "dialogue", "character": "ALICE", "parenthetical": "quietly", "text": "Did you bring the drive?", "dual": false}
{"title": "Diner", "source": "local", "scene_number": 1, "heading": "INT. DINER - NIGHT", "element_index": 2, "type": "dialogue", "character": "BOB", "parenthetical": null, "text": "Right here.", "dual": true}
```

Bob's line carries `"dual": true` because `^` marks speech that overlaps Alice's. The [quick start](https://atacanymc.github.io/rtfs/quickstart.html) continues from this file.

## Use it

### Command line

```bash
rtfs convert draft.fdx --format fountain -o draft.fountain     # change format
rtfs export draft.fountain --pdf draft.pdf                     # print a US Letter PDF
rtfs lint draft.fountain --format github                       # annotate a pull request
rtfs breakdown draft.fountain                                  # locations, cast, page estimate

rtfs search "The Matrix"                                       # search public script archives
rtfs get "The Matrix" --character MORPHEUS --scene-range 1-20  # fetch, parse, and filter
```

Every command and option: [CLI reference](https://atacanymc.github.io/rtfs/reference/cli.html).

### Python

```python
from rtfs import compute_stats, parse_file

doc = parse_file("diner.fountain")
for speaker in compute_stats(doc).top_characters:
    print(speaker.character, speaker.dialogue_turns, speaker.word_count)
```

```text
ALICE 1 5
BOB 1 2
```

`parse_file` returns the stable v1 `ScriptDocument`. `parse_file_v2` returns a richer tree with source positions, inline formatting, notes, and diagnostics. Both are strict Pydantic v2 models. Start with the [core guide](https://atacanymc.github.io/rtfs/guides/core.html).

### AI agents (MCP)

A feature screenplay often exceeds 25,000 tokens. The server gives an agent the scene index first, then at most 10 scenes per call. Add it to Claude Desktop, Cursor, or any MCP client:

```json
{
  "mcpServers": {
    "rtfs": {
      "command": "uvx",
      "args": ["--python", "3.12", "--from", "pyrtfs[mcp]", "rtfs", "mcp"]
    }
  }
}
```

It serves 25 tools, 6 resources, and 5 prompts: see the [MCP reference](https://atacanymc.github.io/rtfs/reference/mcp.html) and [how to host it safely](https://atacanymc.github.io/rtfs/mcp-production.html). The repository also ships 9 skills for coding agents: `npx skills add AtaCanYmc/rtfs`.

### HTTP API

```bash
docker run -p 8000:8000 -e RTFS_CACHE_URL=memory:// ghcr.io/atacanymc/rtfs:latest
curl -s "http://127.0.0.1:8000/search?q=The%20Matrix"
```

API keys, rate limits, and Prometheus metrics are built in. Authentication is off until you set `RTFS_API_KEYS`. See the [API guide](https://atacanymc.github.io/rtfs/guides/api.html).

### Browser

[`rtfs-parser-wasm`](https://www.npmjs.com/package/rtfs-parser-wasm) runs the same Python parsers client-side through Pyodide. Try it in the [playground](https://atacanymc.github.io/rtfs/playground.html). PDF needs the Python runtime.

## Compare drafts

`rtfs` matches scenes and speeches between two drafts, so a moved scene is reported as a move and not as a deletion plus an insertion.

```bash
rtfs revise diff draft-a.fountain draft-b.fountain
```

Record identities for both drafts and you can also compile the change into a patch. A patch applies only to the exact draft it was made from, all or nothing.

```bash
rtfs identity init draft-a.fountain --lineage pilot --revision a -o a.json
rtfs identity advance a.json draft-a.fountain draft-b.fountain --revision b -o b.json
rtfs revise compile draft-a.fountain draft-b.fountain --before-snapshot a.json --after-snapshot b.json -o ab.patch.json
rtfs revise apply ab.patch.json draft-a.fountain --snapshot a.json --format fountain -o rebuilt.fountain
```

When a match is ambiguous, `advance` exits with code `3` and asks for a decision instead of guessing. Read the [revision guide](https://atacanymc.github.io/rtfs/semantic-revision.html).

## How it works

![Pipeline: providers return raw scripts, parsers build one document tree, exporters and servers read it](https://raw.githubusercontent.com/AtaCanYmc/rtfs/main/assets/diagrams/rtfs-pipeline.svg)

1. **Find.** Providers search IMSDb, Script Slug, TV Writing, and SubsLikeScript in parallel. Results are ranked by title match and source quality. Transcripts are a fallback you opt into with `--allow-transcript`, because they lack scene headings and action.
2. **Parse.** PDF text has no structure, only positions. `rtfs` groups lines by their left margin to tell action from dialogue from character cues, and finds side-by-side dialogue by vertical overlap. Final Draft, Fountain, HTML, and transcripts have their own parsers.
3. **Export.** Every parser builds the same document tree. JSON, JSONL, Fountain, Final Draft, and plain text come from that tree. The v2 exporters list anything the target format cannot hold.

What each parser and exporter supports: [capability matrix](https://atacanymc.github.io/rtfs/parser-capability-matrix.html).

## Trust

- **Network.** Provider requests go through one client that blocks private addresses, pins DNS, and repeats the check on every redirect. Providers follow links only to their own hosts.
- **Files.** XML entities are disabled, PDFs have page limits, and image-only PDFs raise a clear error instead of returning an empty script.
- **Tests.** CI runs on Linux, macOS, and Windows, gates parser quality against a labeled corpus, and fuzzes every parser nightly.
- **Releases.** PyPI files and Docker images carry signed attestations. The [security policy](https://github.com/AtaCanYmc/rtfs/blob/main/SECURITY.md) shows how to verify an image and how to report a vulnerability.

Screenplays belong to their owners. `rtfs` fetches pages that archives publish. You are responsible for how you use the text.

## Documentation

| I want to | Read |
| :--- | :--- |
| Get a first result | [Quick start](https://atacanymc.github.io/rtfs/quickstart.html) |
| Build a dataset | [Recipes](https://atacanymc.github.io/rtfs/guides/recipes.html) |
| Look up a flag or a tool | [CLI reference](https://atacanymc.github.io/rtfs/reference/cli.html), [MCP reference](https://atacanymc.github.io/rtfs/reference/mcp.html) |
| Embed `rtfs` in Python | [Core](https://atacanymc.github.io/rtfs/guides/core.html), [parsers](https://atacanymc.github.io/rtfs/guides/parsers.html), [exporters](https://atacanymc.github.io/rtfs/guides/exporters.html) |
| Run a service | [HTTP API](https://atacanymc.github.io/rtfs/guides/api.html), [MCP in production](https://atacanymc.github.io/rtfs/mcp-production.html) |
| Add a script archive | [Plugin kit](https://atacanymc.github.io/rtfs/guides/plugin-kit.html) |
| Track a script across drafts | [Diff and patch](https://atacanymc.github.io/rtfs/semantic-revision.html), [identity SDK](https://atacanymc.github.io/rtfs/guides/identity-sdk.html) |

## Contribute

```bash
make install && make check
```

`make check` runs the linter, the formatter, the type checker, and the tests. Read [CONTRIBUTING.md](https://github.com/AtaCanYmc/rtfs/blob/main/CONTRIBUTING.md) for conventions and [ROADMAP.md](https://github.com/AtaCanYmc/rtfs/blob/main/ROADMAP.md) for what comes next.

## License

[AGPL-3.0-or-later](https://github.com/AtaCanYmc/rtfs/blob/main/LICENSE), because PDF parsing builds on PyMuPDF, which is licensed under the AGPL. Copyright (c) 2026 AtaCanYmc.

[![rtfs on Product Hunt](https://api.producthunt.com/widgets/embed-image/v1/featured.svg?post_id=1346351&theme=light&t=1796580156445)](https://www.producthunt.com/products/rtfs?embed=true&utm_source=badge-featured&utm_medium=badge&utm_campaign=badge-rtfs)

<!-- mcp-name: io.github.AtaCanYmc/rtfs -->
