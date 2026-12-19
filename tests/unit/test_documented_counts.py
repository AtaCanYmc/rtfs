"""Documented counts (MCP tools, CLI commands, skills) must match the code.

Hand-written numbers drift. This test derives each count from the code and checks every claim in
tracked docs, so a change that adds a tool or command fails until the docs are updated. Test
counts change with every PR, so docs must not hard-code them at all.
"""

from __future__ import annotations

import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = ("CHANGELOG.md", "benchmarks/", "tests/")


def _docs() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "*.md", "*.txt", "*.html"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return [ROOT / name for name in out.split("\0") if name and not name.startswith(EXCLUDED)]


def _mcp_counts(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    registered = {"tools": 0, "resources": 0, "prompts": 0}

    class FakeFastMCP:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def _count(self, kind: str):  # type: ignore[no-untyped-def]
            def register(fn):  # type: ignore[no-untyped-def]
                registered[kind] += 1
                return fn

            return register

        def tool(self):  # type: ignore[no-untyped-def]
            return self._count("tools")

        def resource(self, _uri: str):  # type: ignore[no-untyped-def]
            return self._count("resources")

        def prompt(self):  # type: ignore[no-untyped-def]
            return self._count("prompts")

    for name in ("mcp", "mcp.server", "mcp.server.fastmcp"):
        module = types.ModuleType(name)
        module.__path__ = []  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, name, module)
    sys.modules["mcp.server.fastmcp"].FastMCP = FakeFastMCP  # type: ignore[attr-defined]
    sys.modules["mcp.server.fastmcp"].Context = object  # type: ignore[attr-defined]
    from rtfs.mcp.server import create_mcp_server

    create_mcp_server(cache="memory://")  # full surface, not --read-only
    return registered


def _actual(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    from rtfs.cli.main import app

    counts = _mcp_counts(monkeypatch)
    # `rtfs --help` lists commands and command groups side by side.
    counts["commands"] = len(app.registered_commands) + len(app.registered_groups)
    counts["skills"] = len(list((ROOT / "skills").glob("*/SKILL.md")))
    return counts


PATTERNS = {
    "tools": re.compile(r"\b(\d+) (?:MCP |FastMCP )?tools\b", re.IGNORECASE),
    "resources": re.compile(r"\b(\d+) resources\b", re.IGNORECASE),
    "prompts": re.compile(r"\b(\d+) (?:Jinja2[- ])?prompts\b", re.IGNORECASE),
    "commands": re.compile(r"\b(\d+) (?:Typer |CLI )?commands\b", re.IGNORECASE),
    "skills": re.compile(r"\b(\d+)[- ](?:agent )?skills?\b(?! (?:pack|parity))", re.IGNORECASE),
}
TEST_COUNT = re.compile(r"\b\d[\d,]* (?:unit |collected )?tests\b", re.IGNORECASE)


def test_documented_counts_match_code(monkeypatch: pytest.MonkeyPatch) -> None:
    actual = _actual(monkeypatch)
    assert actual["tools"] and actual["commands"] and actual["skills"]
    problems = []
    for path in _docs():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            where = f"{path.relative_to(ROOT)}:{number}"
            for kind, pattern in PATTERNS.items():
                for match in pattern.finditer(line):
                    if int(match.group(1)) != actual[kind]:
                        problems.append(
                            f"{where}: says {match.group(0)!r}, code has {actual[kind]}"
                        )
            for match in TEST_COUNT.finditer(line):
                problems.append(f"{where}: hard-coded test count {match.group(0)!r}")
    assert not problems, "\n".join(problems)
