"""Offline check of relative Markdown links and heading anchors.

Checks every git-tracked ``*.md`` file: each relative link must resolve to an existing file or
directory in the repository, and each ``#fragment`` must name a heading in the target Markdown
file. External ``http(s)``/``mailto`` links are not fetched. Exits 1 and lists problems if any.

Usage: python scripts/check_docs.py [FILE.md ...]
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata
from functools import cache
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1")
# [text](target "title") and ![alt](target); the target stops at whitespace or ')'.
INLINE_LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REFERENCE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
HTML_ATTR = re.compile(r"""<(?:a|img)\b[^>]*?\b(?:href|src)=["']([^"']+)["']""", re.IGNORECASE)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
HTML_ANCHOR = re.compile(r"""<a\s[^>]*?\b(?:name|id)=["']([^"']+)["']""", re.IGNORECASE)
SKIP = ("http://", "https://", "mailto:", "tel:", "data:", "ftp://")


def tracked_markdown() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "*.md"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    return [ROOT / name for name in out.decode("utf-8").split("\0") if name]


def _lines(path: Path) -> list[str]:
    """Lines with fenced code blocks blanked so their contents are ignored."""
    lines, fenced, marker = [], False, ""
    for line in path.read_text(encoding="utf-8").splitlines():
        match = FENCE.match(line)
        if match and (not fenced or match.group(1) == marker):
            fenced, marker = not fenced, match.group(1)
            lines.append("")
            continue
        lines.append("" if fenced else line)
    return lines


def slug(text: str) -> str:
    """GitHub's heading anchor algorithm."""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links keep their text
    text = text.replace("`", "")
    text = unicodedata.normalize("NFC", text).strip().lower()
    text = "".join(ch for ch in text if ch.isalnum() or ch in " -_" or ch.isspace())
    return re.sub(r"\s", "-", text)


@cache
def anchors(path: Path) -> frozenset[str]:
    seen: dict[str, int] = {}
    found: set[str] = set()
    for line in _lines(path):
        found.update(HTML_ANCHOR.findall(line))
        match = HEADING.match(line)
        if not match:
            continue
        base = slug(match.group(2))
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    return frozenset(found)


def links(path: Path) -> list[tuple[int, str]]:
    found = []
    for number, line in enumerate(_lines(path), 1):
        text = INLINE_CODE.sub("", line)
        targets = INLINE_LINK.findall(text) + HTML_ATTR.findall(text)
        reference = REFERENCE.match(text)
        if reference:
            targets.append(reference.group(1))
        found.extend((number, target) for target in targets)
    return found


def _exists_exactly(path: Path) -> bool:
    """Exists with exactly this letter case, so macOS and Windows agree with Linux CI."""
    if not path.exists():
        return False
    for part in (path, *path.parents):
        if part.parent == part:
            break
        if part.name not in {entry.name for entry in part.parent.iterdir()}:
            return False
    return True


def check(path: Path, root: Path = ROOT) -> list[str]:
    problems = []
    for number, target in links(path):
        if target.lower().startswith(SKIP) or target.startswith("{{"):
            continue
        location, _, fragment = target.partition("#")
        location = unquote(location.split("?", 1)[0])
        resolved = (path.parent / location).resolve() if location else path
        where = f"{path.relative_to(root)}:{number}"
        if location and (
            # resolve() adopts the on-disk letter case on Windows, so check the literal path.
            not _exists_exactly(Path(os.path.abspath(path.parent / location)))
            or root not in (resolved, *resolved.parents)
        ):
            problems.append(f"{where}: missing link target {target!r}")
            continue
        if fragment and resolved.suffix.lower() == ".md" and resolved.is_file():
            if unquote(fragment).lower() not in anchors(resolved):
                problems.append(f"{where}: missing anchor #{fragment} in {target!r}")
    return problems


def main(argv: list[str]) -> int:
    files = [Path(arg).resolve() for arg in argv] or tracked_markdown()
    problems = [problem for path in files for problem in check(path)]
    for problem in problems:
        print(problem)
    print(f"Checked {len(files)} Markdown files: {len(problems)} broken link(s).", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
