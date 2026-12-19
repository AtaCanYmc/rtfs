"""Supply-chain rules for GitHub workflows: pinned actions and least-privilege tokens."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
USES = re.compile(r"^\s*(?:- )?uses:\s*(.+)$", re.MULTILINE)
# Dependabot keeps the version comment in step with the SHA when it bumps an action.
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+(?:\.\d+)+")


def test_workflows_found() -> None:
    assert WORKFLOWS


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_actions_are_pinned_by_sha(path: Path) -> None:
    refs = [ref.strip() for ref in USES.findall(path.read_text(encoding="utf-8"))]
    unpinned = [ref for ref in refs if not ref.startswith("./") and not PINNED.fullmatch(ref)]
    assert not unpinned, f"pin by full commit SHA with a '# vX.Y.Z' comment: {unpinned}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_workflow_token_is_read_only_by_default(path: Path) -> None:
    """Jobs that need more must ask for it in their own `permissions` block."""
    text = path.read_text(encoding="utf-8")
    assert re.search(r"^permissions:\n  contents: read\n(?! )", text, re.MULTILINE)
