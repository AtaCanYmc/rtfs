from __future__ import annotations

from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[2]
CHECKER = run_path(str(ROOT / "scripts" / "check_docs.py"))


def test_repository_markdown_links_resolve() -> None:
    files = CHECKER["tracked_markdown"]()
    problems = [problem for path in files for problem in CHECKER["check"](path)]
    assert not problems, "\n".join(problems)


def test_checker_reports_missing_files_and_anchors(tmp_path: Path) -> None:
    (tmp_path / "other.md").write_text("# Other Page\n\n## Same\n\n## Same\n", encoding="utf-8")
    page = tmp_path / "page.md"
    page.write_text(
        "# Title `code`\n\n"
        "[a](#title-code) [b](other.md#other-page) [c](other.md#same-1) [d](https://x.invalid)\n"
        "[bad anchor](#nope) [bad file](missing.md) [bad remote](other.md#gone) [case](OTHER.md)\n"
        "`[inline](ignored.md)`\n\n```\n[fenced](ignored.md)\n```\n\n"
        "[ref]: other.md#same\n",
        encoding="utf-8",
    )
    problems = CHECKER["check"](page, tmp_path)
    assert [problem.split(": ", 1)[1] for problem in problems] == [
        "missing anchor #nope in '#nope'",
        "missing link target 'missing.md'",
        "missing anchor #gone in 'other.md#gone'",
        "missing link target 'OTHER.md'",
    ]


def test_slug_matches_github_headings() -> None:
    slug = CHECKER["slug"]
    assert slug("Semantic patch application (Milestone 19C)") == (
        "semantic-patch-application-milestone-19c"
    )
    assert slug("CLI & FastMCP Server (`rtfs.cli` & `rtfs.mcp`)") == (
        "cli--fastmcp-server-rtfscli--rtfsmcp"
    )
