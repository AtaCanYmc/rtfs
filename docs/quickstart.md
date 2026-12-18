# RTFS Quick Start — Turn Screenplays into Structured, Queryable Data

[![Install RTFS and choose direct Python access or the MCP integration.](diagrams/getting-started.svg)](diagrams/getting-started.html)

## Installation

```bash
pip install pyrtfs              # Core CLI + SDK + parsers
pip install "pyrtfs[mcp]"       # FastMCP server
pip install "pyrtfs[api]"       # FastAPI HTTP server
pip install "pyrtfs[all]"       # All optional extras
```

## 5-Minute Python SDK Example

```python
from rtfs.core.client import RTFSClient

client = RTFSClient()
doc = client.parse_local("path/to/script.fountain")
print(doc.metadata.title, len(doc.scenes))
```

## 5-Minute MCP Example

```bash
rtfs mcp --read-only
```

## Error Catalog & Troubleshooting

- `ScriptNotFoundError` (`LookupError`): No matching screenplay found.
- `ProviderError`: All active screenplay providers failed.
- `UnsupportedFormatError` (`ValueError`): Unsupported file extension or `content_type`.
- `ScannedPdfError`: Image-only PDF; pass `--ocr` (requires `pyrtfs[ocr]` + `tesseract`).

## Launch Positioning & Demo Sequence

- **Tagline**: *Turn screenplays into structured, queryable data.*
- **Demo**:
  1. `rtfs parse script.fountain --format json`
  2. `rtfs lint script.fountain --format rich`
  3. `rtfs mcp --read-only`
