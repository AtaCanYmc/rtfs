from __future__ import annotations

import json
from pathlib import Path


def test_canonical_docs_and_schemas_exist() -> None:
    required = [
        "docs/quickstart.md",
        "docs/parser-capability-matrix.md",
        "docs/mcp-production.md",
        "docs/adr-ast-v2.md",
        "docs/schema.v1.json",
        "docs/schema.v2.json",
        "server.json",
    ]
    for rel in required:
        assert Path(rel).exists(), f"Missing canonical doc: {rel}"

    server_meta = json.loads(Path("server.json").read_text(encoding="utf-8"))
    assert server_meta["packages"][0]["identifier"] == "pyrtfs"
