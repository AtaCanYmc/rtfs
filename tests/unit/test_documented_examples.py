"""Commands, imports, and offline Python examples in tracked Markdown must work."""

from __future__ import annotations

import ast
import contextlib
import importlib
import io
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer.main

from rtfs.cli.main import app

ROOT = Path(__file__).resolve().parents[2]
FENCE = re.compile(r"^ *```(\w*)\n(.*?)^ *```", re.DOTALL | re.MULTILINE)
RUNNABLE = ["README.md", "docs/quickstart.md", "docs/guides/parsers.md", "docs/guides/exporters.md"]


def _markdown() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [name for name in out.splitlines() if name != "CHANGELOG.md"]


def _blocks(name: str) -> list[tuple[str, str]]:
    return FENCE.findall((ROOT / name).read_text(encoding="utf-8"))


def _command_problem(line: str) -> str | None:
    words = shlex.split(line, comments=True)
    command: Any = typer.main.get_command(app)
    index = 1
    while index < len(words) and words[index] in getattr(command, "commands", {}):
        command = command.commands[words[index]]
        index += 1
    if hasattr(command, "commands") and index < len(words) and not words[index].startswith("-"):
        return f"unknown command {words[index]!r}"
    known = {opt for p in command.params for opt in (*p.opts, *p.secondary_opts)} | {"--help"}
    for word in words[index:]:
        if word in ("|", ">", "&&", "&"):
            break
        if re.match(r"--?[a-z]", word) and word.split("=")[0] not in known:
            return f"unknown option {word!r}"
    return None


def test_documented_commands_exist() -> None:
    checked, problems = 0, []
    for name in _markdown():
        for language, body in _blocks(name):
            if language not in ("bash", "sh"):
                continue
            for line in body.replace("\\\n", " ").splitlines():
                if line.strip().startswith("rtfs "):
                    checked += 1
                    if problem := _command_problem(line.strip()):
                        problems.append(f"{name}: {problem} in: {line.strip()}")
    assert checked > 50
    assert not problems, "\n".join(problems)


def test_documented_imports_exist() -> None:
    problems = []
    for name in _markdown():
        for language, body in _blocks(name):
            if language != "python":
                continue
            for node in ast.walk(ast.parse(body)):
                if not isinstance(node, ast.ImportFrom) or not (node.module or "").startswith(
                    "rtfs"
                ):
                    continue
                try:
                    module = importlib.import_module(str(node.module))
                except ImportError as exc:
                    problems.append(f"{name}: {exc}")
                    continue
                problems += [
                    f"{name}: {node.module} has no {alias.name}"
                    for alias in node.names
                    if not hasattr(module, alias.name)
                ]
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("name", RUNNABLE)
def test_offline_python_examples_run(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    blocks = _blocks(name)
    for language, body in blocks:
        if language == "fountain":
            Path("diner.fountain").write_text(body, encoding="utf-8")
    namespace: dict[str, Any] = {}
    ran = 0
    for index, (language, body) in enumerate(blocks):
        if language != "python":
            continue
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exec(compile(body, f"{name} example {index}", "exec"), namespace)
        ran += 1
        following = blocks[index + 1] if index + 1 < len(blocks) else ("", "")
        if following[0] == "text":
            assert output.getvalue() == following[1], name
    assert ran
