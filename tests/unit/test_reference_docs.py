from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_reference  # noqa: E402

STALE = "is out of date: run `make docs-reference`"


def test_cli_reference_matches_the_code() -> None:
    page = (ROOT / "docs/reference/cli.md").read_text(encoding="utf-8")
    assert page == gen_reference.cli_reference(), f"docs/reference/cli.md {STALE}"


def test_mcp_reference_matches_the_code() -> None:
    pytest.importorskip("mcp.server.fastmcp")
    page = (ROOT / "docs/reference/mcp.md").read_text(encoding="utf-8")
    assert page == gen_reference.mcp_reference(), f"docs/reference/mcp.md {STALE}"
