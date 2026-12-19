from __future__ import annotations

import json
import tomllib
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


def test_server_json_launches_an_existing_executable_with_the_mcp_extra() -> None:
    """Clients run `uvx <runtimeArguments> <identifier>==<version> <packageArguments>`."""
    package = json.loads(Path("server.json").read_text(encoding="utf-8"))["packages"][0]
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert package["runtimeHint"] == "uvx"
    # uvx runs the executable that has the same name as the package.
    assert project["scripts"][package["identifier"]] == project["scripts"]["rtfs"]
    runtime_args = {arg["name"]: arg["value"] for arg in package["runtimeArguments"]}
    assert runtime_args["--with"] == "pyrtfs[mcp]"
    assert "mcp" in project["optional-dependencies"]
    assert [arg["value"] for arg in package["packageArguments"]] == ["mcp"]
